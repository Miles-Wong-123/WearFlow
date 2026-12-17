package com.wearflow.app

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

import android.content.ActivityNotFoundException
import android.graphics.ImageDecoder
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.core.content.FileProvider
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File

private class Draft(val row: JSONObject) {
    var picked by mutableStateOf(true)
    var category by mutableStateOf(row.value("category"))
    var audience by mutableStateOf(row.value("audience"))
    var color by mutableStateOf(row.value("color"))
    var pattern by mutableStateOf(row.value("pattern"))
    var material by mutableStateOf(row.value("material"))
    fun data() = json("id" to row.value("id"), "category" to category, "audience" to audience,
        "color" to color, "pattern" to pattern, "material" to material)
}

@Composable
fun Upload(s: Studio) {
    val context = LocalContext.current
    val client = s.api ?: return
    val cameraUri = remember {
        val dir = File(context.cacheDir, "camera").apply { mkdirs() }
        FileProvider.getUriForFile(context, context.packageName + ".photos", File(dir, "capture.jpg"))
    }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) {
        if (it) { s.photo = cameraUri; s.upload = null }
    }
    val gallery = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) {
        if (it != null) { s.photo = it; s.upload = null }
    }
    val upload = s.upload
    val photo = s.photo
    if (upload == null) {
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Action("拍照", Modifier.weight(1f), false, !s.busy) {
                try { camera.launch(cameraUri) }
                catch (_: ActivityNotFoundException) { s.alert = "没有可用的相机，请从相册选择" }
            }
            Action("从相册选择", Modifier.weight(1f), false, !s.busy) {
                gallery.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
            }
        }
        if (photo != null) {
            val preview by produceState<android.graphics.Bitmap?>(null, photo) {
                value = withContext(Dispatchers.IO) {
                    runCatching {
                        ImageDecoder.decodeBitmap(ImageDecoder.createSource(context.contentResolver, photo)) { d, info, _ ->
                            d.setTargetSampleSize((maxOf(info.size.width, info.size.height) / 720).coerceAtLeast(1))
                        }
                    }.getOrNull()
                }
            }
            preview?.let { Image(it.asImageBitmap(), "已选照片", Modifier.fillMaxWidth().height(180.dp)) }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Action("自动识别抠图", Modifier.weight(1f), s.auto, !s.busy) { s.auto = true }
            Action("手动录入", Modifier.weight(1f), !s.auto, !s.busy) { s.auto = false }
        }
        Label(if (s.auto) "由原有 AI 服务识别并提取单品，确认后才加入衣柜。"
            else "整张照片作为一件衣物，适合已有的单品图。", 13, color = Muted, lines = 3)
        Action(if (s.busy) "正在上传…" else "上传照片", Modifier.fillMaxWidth(), enabled = !s.busy && photo != null) {
            s.startUpload()
        }
        return
    }
    if (upload.pending()) {
        Label("正在识别与抠图  " + upload.value("completed_items") + " / " + upload.value("total_items").ifBlank { "…" })
        if (s.busy) {
            LinearProgressIndicator(Modifier.fillMaxWidth(), color = Cyan, trackColor = CyanWash)
            Action("暂停查询", primary = false) { s.stopWaiting() }
        }
        else Action("继续查询") { s.startUpload() }
    } else if (upload.value("status") == "ready") {
        val drafts = remember(upload) {
            upload.getJSONArray("candidates").rows().filterNot { it.optBoolean("confirmed") }.map { Draft(it) }
        }
        if (drafts.isEmpty()) Label("没有可保存的单品，请换一张照片")
        drafts.forEach { d ->
            Row(verticalAlignment = middle) {
                Remote(client, d.row.value("image_url"), "单品图", Modifier.size(124.dp))
                Checkbox(d.picked, { d.picked = it }, colors = CheckboxDefaults.colors(checkedColor = CyanDeep))
                Label("加入衣柜")
            }
            if (d.picked) {
                for ((options, choice) in listOf(slots to d.category, audiences to d.audience)) {
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        options.forEach { (key, name) ->
                            Action(name, Modifier.weight(1f), key == choice) {
                                if (options === slots) d.category = key else d.audience = key
                            }
                        }
                    }
                }
                Field("颜色", d.color) { d.color = it.take(120) }
                Field("图案", d.pattern) { d.pattern = it.take(120) }
                Field("材质", d.material) { d.material = it.take(120) }
            }
            HorizontalDivider()
        }
        val picked = drafts.filter { it.picked }
        val ready = picked.all { it.audience in audiences && it.category in slots }
        if (!ready) Label("请选择类别和适用人群", color = Ink)
        Action("确认入库（${picked.size}）", Modifier.fillMaxWidth(),
            enabled = ready && picked.isNotEmpty() && !s.busy) { s.confirm(picked.map { it.data() }) }
    } else Label(upload.value("error").ifBlank { "识别未完成，可改用手动录入" }, color = Ink, lines = 5)
    if (!s.busy) Action("重新选择", Modifier.fillMaxWidth(), false) { s.upload = null; s.alert = "" }
}
