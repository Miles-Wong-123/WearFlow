package com.wearflow.app

import android.content.ContentResolver
import android.graphics.Bitmap
import android.graphics.ImageDecoder
import android.net.Uri
import android.util.LruCache
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import okhttp3.Cookie
import okhttp3.CookieJar
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.nio.ByteBuffer
import java.util.concurrent.TimeUnit

fun JSONObject.value(key: String) = if (isNull(key)) "" else optString(key)
fun JSONArray.rows() = List(length()) { getJSONObject(it) }
fun JSONObject.pending() = value("status") in listOf("queued", "processing")
fun json(vararg fields: Pair<String, Any>) = JSONObject(mapOf(*fields))

class ApiError(val code: Int, message: String) : IOException(message)

class Api(address: String) {
    @Volatile var onSessionExpired: (() -> Unit)? = null
    val base = address.trim().trimEnd('/').toHttpUrl().also {
        require((it.isHttps || it.host in listOf("localhost", "127.0.0.1")) &&
            it.username.isEmpty() && it.password.isEmpty() && it.encodedPath == "/" &&
            it.query == null && it.fragment == null) { "请填写 HTTPS 服务器地址或本机地址" }
    }
    // One in-memory cookie jar and image cache per login. No credentials on disk.
    private val client = OkHttpClient.Builder()
        .followRedirects(false)
        .connectionPool(okhttp3.ConnectionPool(5, 2, TimeUnit.SECONDS))
        .callTimeout(60, TimeUnit.SECONDS)
        .cookieJar(object : CookieJar {
            @Volatile private var session: Cookie? = null
            override fun saveFromResponse(url: HttpUrl, cookies: List<Cookie>) {
                cookies.firstOrNull { it.name == "aida_session" }?.let { session = it }
            }
            override fun loadForRequest(url: HttpUrl) =
                listOfNotNull(session?.takeIf { it.matches(url) && it.expiresAt > System.currentTimeMillis() })
        }).build()

    // Never replay a write after a connection failure. Reads may reopen stale sockets.
    private val writer = client.newBuilder().retryOnConnectionFailure(false).build()
    private val images = object : LruCache<String, Bitmap>(32 * 1024 * 1024) {
        override fun sizeOf(key: String, value: Bitmap) = value.allocationByteCount
    }

    private suspend fun fetch(path: String, body: RequestBody? = null, method: String = "POST") =
        withContext(Dispatchers.IO) {
            require(path.startsWith("/api/v1/") || path.startsWith("/starter/"))
            val builder = Request.Builder().url(base.toString().dropLast(1) + path)
            if (body != null) builder.header("X-Aida-Request", "1").method(method, body)
            (if (body == null) client else writer).newCall(builder.build()).execute().use { response ->
                val data = response.body?.bytes() ?: throw IOException()
                if (!response.isSuccessful) {
                    if (response.code == 401) onSessionExpired?.invoke()
                    val reason = runCatching { JSONObject(String(data)).opt("detail") as? String }.getOrNull()
                    throw ApiError(response.code, reason ?: "请求失败（${response.code}）")
                }
                data
            }
        }

    suspend fun image(path: String, size: Int): Bitmap {
        val key = "$size:$path"
        images.get(key)?.let { return it }
        val bytes = fetch(path)
        return withContext(Dispatchers.Default) {
            ImageDecoder.decodeBitmap(ImageDecoder.createSource(ByteBuffer.wrap(bytes))) { decoder, info, _ ->
                decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
                val ratio = maxOf(info.size.width, info.size.height) / size.toFloat()
                if (ratio > 1) decoder.setTargetSize((info.size.width / ratio).toInt().coerceAtLeast(1),
                    (info.size.height / ratio).toInt().coerceAtLeast(1))
            }.also { images.put(key, it) }
        }
    }

    suspend fun download(resolver: ContentResolver, uri: Uri, path: String) {
        val bytes = fetch(path)
        withContext(Dispatchers.IO) {
            val bitmap = ImageDecoder.decodeBitmap(ImageDecoder.createSource(ByteBuffer.wrap(bytes)))
            val saved = resolver.openOutputStream(uri)?.use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
            if (saved != true) throw IOException("图片保存失败")
        }
    }

    suspend fun list(path: String) = JSONArray(String(fetch("/api/v1/$path"))).rows()

    suspend fun request(path: String, data: JSONObject? = null, method: String = "POST") =
        JSONObject(String(fetch("/api/v1/$path",
            data?.toString()?.toRequestBody("application/json".toMediaType()), method)))

    private suspend fun photoPart(resolver: ContentResolver, uri: Uri) =
        withContext(Dispatchers.IO) {
            val bytes = resolver.openInputStream(uri)?.use { input ->
                val buffer = java.io.ByteArrayOutputStream()
                val chunk = ByteArray(8192)
                while (true) {
                    val count = input.read(chunk)
                    if (count < 0) break
                    require(buffer.size() + count <= 20 * 1024 * 1024) { "请选择 20 MB 以内的图片" }
                    buffer.write(chunk, 0, count)
                }
                buffer.toByteArray()
            } ?: error("无法读取图片")
            MultipartBody.Builder().setType(MultipartBody.FORM)
                .addFormDataPart("file", "photo", bytes.toRequestBody(resolver.getType(uri)?.toMediaType()))
        }

    suspend fun avatar(resolver: ContentResolver, uri: Uri): JSONObject {
        val body = photoPart(resolver, uri).build()
        return JSONObject(String(fetch("/api/v1/auth/avatar", body)))
    }

    suspend fun upload(resolver: ContentResolver, uri: Uri, mode: String, model: String): JSONObject {
        val body = photoPart(resolver, uri)
            .addFormDataPart("mode", mode)
            .addFormDataPart("preview_model_id", model)
            .build()
        return JSONObject(String(fetch("/api/v1/uploads", body)))
    }

    suspend fun awaitResult(path: String, first: JSONObject, progress: (JSONObject) -> Unit = {}): JSONObject {
        var result = first
        while (result.pending()) {
            progress(result)
            delay(1800)
            result = request("$path/${first.getString("id")}")
        }
        return result
    }
}
