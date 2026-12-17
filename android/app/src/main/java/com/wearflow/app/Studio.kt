package com.wearflow.app

import android.app.Application
import android.net.Uri
import androidx.compose.runtime.*
import androidx.core.content.edit
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.*
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.util.UUID

const val DEFAULT_SERVER = "https://114.132.247.164"
private val serverPreference = if (BuildConfig.DEBUG) "debugCloudServer" else "server"
const val STANDING = "standing-v1"
const val COMMUNITY = "community-v1"

val slots = linkedMapOf("top" to "上装", "bottom" to "下装", "shoes" to "鞋子")
val audiences = linkedMapOf("women" to "女装", "men" to "男装", "unisex" to "男女共用")

// Browsing groups are independent of the server's three try-on slots.
enum class ClothingGroup(val title: String, val icon: Int) {
    Dress("连衣裙", R.drawable.ic_dress),
    Coat("外套", R.drawable.ic_coat),
    Top("上衣", R.drawable.ic_top),
    Bottom("下装", R.drawable.ic_bottom),
    Socks("袜子", R.drawable.ic_socks),
    Shoes("鞋子", R.drawable.ic_heel),
    Accessory("饰品", R.drawable.ic_jewel);

    companion object {
        fun infer(slot: String, name: String) = when {
            "连衣裙" in name -> Dress
            listOf("外套", "夹克", "皮衣", "风衣", "大衣", "羽绒服", "冲锋衣").any { it in name } -> Coat
            "袜" in name -> Socks
            listOf("饰品", "项链", "手链", "耳环", "围巾", "帽子").any { it in name } -> Accessory
            slot == "bottom" -> Bottom
            slot == "shoes" -> Shoes
            else -> Top
        }
    }
}

data class Piece(val id: String, val name: String, val slot: String, val image: String,
                 val audience: String, val layers: JSONObject?,
                 val group: ClothingGroup = ClothingGroup.infer(slot, name),
                 val communityKey: String? = null) {
    val localOnly get() = communityKey != null && id == communityKey
    fun fits(model: String) = audience == "unisex" ||
        (model == "young-man" && audience == "men") || (model == "young-woman" && audience == "women")
}

fun JSONObject.piece() = Piece(getString("id"), getString("name"), getString("category"),
    getString("image_url"), value("audience").ifEmpty { "unisex" }, optJSONObject("previews"),
    communityKey = value("community_key").ifBlank { null })

private fun communityCatalog(app: Application): Map<String, Piece> {
    val rows = app.assets.open("$COMMUNITY/catalog.json").bufferedReader().use { JSONObject(it.readText()) }
    return rows.keys().asSequence().sorted().associateWith { key ->
        val row = rows.getJSONArray(key)
        Piece(key, row.getString(0), row.getString(1), "", "unisex", null, communityKey = key)
    }
}

fun Throwable.hint() = when (this) {
    is ApiError -> message.orEmpty()
    is IOException -> "连接失败，请检查服务地址和网络后重试"
    is IllegalArgumentException -> "请检查填写的内容、图片大小和服务器地址"
    else -> message ?: "操作失败，请重试"
}

enum class Tab(val title: String, val icon: Int) {
    Community("社区", R.drawable.ic_compass), Wardrobe("衣柜", R.drawable.ic_hanger), Profile("我的", R.drawable.ic_person)
}

enum class Panel { EditName, Search, Favorites, Saved, Models, Closet, Upload, History, Detail }

class Studio(app: Application) : AndroidViewModel(app) {
    private val prefs = app.getSharedPreferences("wearflow", 0)
    var server by mutableStateOf(prefs.getString(serverPreference, DEFAULT_SERVER)!!)
    var api by mutableStateOf<Api?>(null)
        private set
    var username by mutableStateOf("")
    private var profile by mutableStateOf("")
    var tab by mutableStateOf(Tab.Community)
    var email by mutableStateOf("")
    var avatar by mutableStateOf("")
    var panel by mutableStateOf<Panel?>(null)
    var alert by mutableStateOf("")
    var notice by mutableStateOf("")
    var busy by mutableStateOf(false)
    private var task: Job? = null
    fun stopWaiting() { task?.cancel() }
    var likes by mutableStateOf(read("likes"))
    var following by mutableStateOf(read("following"))
    var favorites by mutableStateOf(read("favorites"))
    var saved by mutableStateOf(read("saved"))
    var detail by mutableIntStateOf(0)
    val community = communityCatalog(app)
    var models by mutableStateOf(emptyList<JSONObject>())
    var model by mutableStateOf("young-woman")
    var garments by mutableStateOf(emptyList<Piece>())
    var outfit by mutableStateOf(emptyMap<String, String>())
    var history by mutableStateOf(emptyList<JSONObject>())
    var result by mutableStateOf<JSONObject?>(null)
    private var operation: String? = null
    var newGarment by mutableStateOf<Piece?>(null)
    var upload by mutableStateOf<JSONObject?>(null)
    var photo by mutableStateOf<Uri?>(null)
    var auto by mutableStateOf(true)
    val available get() = garments.filter { it.fits(model) }
    val active get() = models.find { it.value("id") == model }
    val chosen get() = slots.keys.mapNotNull { slot -> available.find { it.id == outfit[slot] } }
    val combination get() = (listOf(model) + slots.keys.map { outfit[it].orEmpty() }).joinToString(":")

    private fun read(key: String) = prefs.getStringSet("$profile/$key", emptySet())!!.toSet()
    private fun toggle(key: String, value: String, current: Set<String>): Set<String> {
        val next = if (value in current) current - value else current + value
        prefs.edit { putStringSet("$profile/$key", next) }
        return next
    }
    fun like(id: Int) { likes = toggle("likes", id.toString(), likes) }
    fun follow(id: Int) { following = toggle("following", id.toString(), following) }
    fun collect(id: Int) { favorites = toggle("favorites", id.toString(), favorites) }
    private fun switchProfile(id: String) {
        profile = id
        likes = read("likes")
        following = read("following")
        favorites = read("favorites")
        saved = read("saved")
    }

    fun show(next: Panel? = null) {
        alert = ""
        panel = next
    }

    fun runTask(block: suspend () -> Unit) {
        if (busy) return
        busy = true
        alert = ""
        task = viewModelScope.launch {
            try { block() }
            catch (e: CancellationException) { throw e }
            catch (e: Exception) {
                if (e is ApiError && e.code == 401 && api != null) clearAccount()
                alert = e.hint()
            } finally { busy = false }
        }
    }

    fun login(client: Api, user: JSONObject, catalog: List<JSONObject>, clothes: List<JSONObject>) {
        require(catalog.isNotEmpty()) { "服务器还没有配置试穿模特" }
        val pieces = clothes.map { it.piece() }
        prefs.edit { putString(serverPreference, client.base.toString().trimEnd('/')) }
        switchProfile("${client.base}${user.getString("email")}")
        updateProfile(user)
        api = client
        client.onSessionExpired = {
            viewModelScope.launch {
                if (api === client) {
                    clearAccount()
                    alert = "登录已过期，请重新登录"
                }
            }
        }
        models = catalog
        refreshGarments(pieces)
        selectModel(catalog.firstOrNull { it.value("id") == model } ?: catalog.first())
        tab = Tab.Wardrobe
        show()
    }

    private fun updateProfile(user: JSONObject) {
        email = user.getString("email")
        username = user.getString("username")
        avatar = user.value("avatar_url")
    }

    fun rename(name: String) {
        val client = api ?: return
        runTask {
            updateProfile(client.request("auth/profile", json("username" to name.trim()), "PATCH"))
            show()
            notice = "用户名已更新"
        }
    }

    fun uploadAvatar(uri: Uri) {
        val client = api ?: return
        runTask {
            updateProfile(client.avatar(getApplication<Application>().contentResolver, uri))
            notice = "头像已更新"
        }
    }

    fun refreshGarments(pieces: List<Piece>) {
        garments = pieces.map { piece ->
            val savedGroup = prefs.getString("$profile/group/${piece.id}", null)
            val group = ClothingGroup.entries.find { it.name == savedGroup }
            if (group == null) piece else piece.copy(group = group)
        }
    }

    fun clearAccount() {
        stopWaiting()
        api?.onSessionExpired = null
        api = null
        switchProfile("")
        username = ""
        email = ""
        avatar = ""
        tab = Tab.Community
        models = emptyList()
        garments = emptyList()
        model = "young-woman"
        outfit = emptyMap()
        history = emptyList()
        result = null
        operation = null
        newGarment = null
        upload = null
        auto = true
        photo = null
        show()
    }

    fun selectModel(row: JSONObject) {
        val samePose = active?.value("pose") == STANDING && row.value("pose") == STANDING
        model = row.getString("id")
        // Only reuse ready layers when switching. A personal preview may be billable.
        val ready = available.filter {
            it.layers?.has(row.value("image_url")) == true ||
                (samePose && it.audience == "unisex" && it.id == outfit[it.slot])
        }
        select(slots.keys.mapNotNull { slot ->
            val piece = ready.find { it.id == outfit[slot] }
                ?: ready.find { it.slot == slot && it.communityKey == null }
            piece?.let { slot to it.id }
        }.toMap())
    }

    fun tryCommunity(keys: List<String>) {
        val client = api ?: return
        fun applySelection() {
            val pieces = keys.map { key -> garments.first { it.communityKey == key } }
            if (pieces.any { !it.fits(model) }) {
                alert = "这件单品的适用人群与当前模特不符，请在衣柜管理中调整"
                return
            }
            select(outfit + pieces.associate { it.slot to it.id })
            tab = Tab.Wardrobe
            show()
        }
        if (keys.all { key -> garments.any { it.communityKey == key } }) {
            applySelection()
        } else runTask {
            try {
                val data = client.request("garments/community", json("keys" to keys))
                refreshGarments(data.getJSONArray("garments").rows().map { it.piece() })
            } catch (e: ApiError) {
                // A beta may ship before main. Only preview on a known matching pose.
                if (e.code !in listOf(404, 405)) throw e
                val missing = keys.filter { key -> garments.none { it.communityKey == key } }
                val previews = JSONObject()
                for (row in models) {
                    val url = row.value("image_url")
                    val prefix = "/starter/v1/${row.value("id")}-"
                    if (garments.any { it.layers?.value(url)?.startsWith(prefix) == true }) {
                        previews.put(url, row.value("id"))
                    }
                }
                if (!previews.has(active?.value("image_url").orEmpty())) throw e
                garments = garments + missing.map { key ->
                    val layers = JSONObject()
                    previews.keys().forEach { url ->
                        layers.put(url, "/starter/$COMMUNITY/${previews.value(url)}-$key.webp")
                    }
                    community.getValue(key).copy(layers = layers)
                }
                notice = "服务器尚未更新，本次仅在本机预览"
            }
            applySelection()
        }
    }

    fun select(next: Map<String, String>) {
        result = null
        operation = null
        outfit = next
    }

    fun wear(piece: Piece) {
        select(if (outfit[piece.slot] == piece.id) outfit - piece.slot else outfit + (piece.slot to piece.id))
    }

    fun restore(key: String) {
        val fields = key.split(':')
        if (fields.first() == "demo") {
            // Legacy saves refer to a retired portrait. Reuse the current model.
            tryCommunity(listOf("0t", "0b", "0s"))
            return
        }
        model = fields.first()
        select(slots.keys.zip(fields.drop(1)).filter { (slot, id) ->
            available.any { it.id == id && it.slot == slot }
        }.toMap())
        tab = Tab.Wardrobe
        show()
    }

    fun changeGroup(piece: Piece, group: ClothingGroup) {
        prefs.edit { putString("$profile/group/${piece.id}", group.name) }
        garments = garments.map { if (it.id == piece.id) it.copy(group = group) else it }
    }

    fun editAudience(piece: Piece, audience: String) {
        val client = api ?: return
        runTask {
            client.request("garments/${piece.id}", json("audience" to audience), "PATCH")
            garments = garments.map { if (it.id == piece.id) it.copy(audience = audience) else it }
            select(chosen.associate { it.slot to it.id })
            notice = "已更新适用人群"
        }
    }

    fun generate() {
        if (chosen.any { it.localOnly }) return
        val client = api ?: return
        val snapshot = combination
        val previous = result
        val key = operation ?: UUID.randomUUID().toString().also { operation = it }
        runTask {
            val job = when (previous?.value("status")) {
                "failed", "uncertain" -> client.request("tryons/${previous.value("id")}/retry", json("operation_key" to key))
                "processing", "queued" -> previous
                else -> client.request("tryons", json("operation_key" to key, "model_id" to model, "items" to outfit))
            }
            if (snapshot == combination) {
                result = job
                operation = null
            }
            val done = client.awaitResult("tryons", job)
            if (snapshot == combination) result = done
            if (done.value("status") != "succeeded") notice = done.value("error").ifBlank { "试穿未完成，可在历史中查看" }
        }
    }

    fun startUpload() {
        val client = api ?: return
        runTask {
            val first = upload ?: client.upload(getApplication<Application>().contentResolver,
                checkNotNull(photo), if (auto) "auto" else "manual", model)
            upload = client.awaitResult("uploads", first) { upload = it }
        }
    }

    fun confirm(items: List<JSONObject>) {
        val client = api ?: return
        runTask {
            val response = client.request("uploads/${upload!!.value("id")}/confirm", json("items" to JSONArray(items)))
            val added = response.getJSONArray("garments").rows().map { it.piece() }
            garments = (added + garments).distinctBy { it.id }
            photo = null
            upload = null
            auto = true
            tab = Tab.Wardrobe
            newGarment = added.firstOrNull { it.fits(model) }
            show()
            notice = if (added.all { it.fits(model) }) "已加入衣柜，共 ${added.size} 件"
                else "已加入衣柜，共 ${added.size} 件。切换模特可查看其他单品"
        }
    }
}
