package com.wearflow.app

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp

import android.content.ActivityNotFoundException
import android.graphics.ImageDecoder
import android.net.Uri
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
    var details by mutableStateOf(false)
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
    var cameraUri by rememberSaveable { mutableStateOf<Uri?>(null) }
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.TakePicture()) {
        if (it && s.api === client) { s.photo = cameraUri; s.alert = "" }
        cameraUri = null
    }
    val gallery = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) {
        if (it != null && s.api === client) { s.photo = it; s.alert = "" }
    }
    val upload = s.upload
    val photo = s.photo
    if (upload == null) {
        if (photo == null) Label("选择一张穿搭照或单品照，自动识别并抠出衣服。", color = Muted, lines = 3)
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Action("拍照", Modifier.weight(1f), false, !s.busy, R.drawable.ic_camera) {
                try {
                    val dir = File(context.cacheDir, "camera").apply { mkdirs() }
                    // Keep the previous preview intact if a retake is cancelled, with bounded cache use.
                    val file = File(dir, if (photo?.lastPathSegment == "capture.jpg") "retake.jpg" else "capture.jpg")
                    val uri = FileProvider.getUriForFile(context, context.packageName + ".photos", file)
                    cameraUri = uri
                    camera.launch(uri)
                } catch (_: ActivityNotFoundException) { s.alert = "没有可用的相机，请从相册选择" }
            }
            Action("从相册选择", Modifier.weight(1f), true, !s.busy, R.drawable.ic_gallery) {
                gallery.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
            }
        }
        if (photo == null) return
        val preview by produceState<Result<android.graphics.Bitmap>?>(null, photo) {
            value = null
            value = withContext(Dispatchers.IO) {
                runCatching {
                    ImageDecoder.decodeBitmap(ImageDecoder.createSource(context.contentResolver, photo)) { d, info, _ ->
                        d.setTargetSampleSize((maxOf(info.size.width, info.size.height) / 720).coerceAtLeast(1))
                    }
                }
            }
        }
        if (preview?.isFailure == true) {
            Label("无法读取照片，请重新拍照或选择其他图片。", lines = 2)
            return
        }
        preview?.getOrNull()?.let { Image(it.asImageBitmap(), "已选照片", Modifier.fillMaxWidth().height(180.dp)) }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Action("自动识别抠图", Modifier.weight(1f), s.auto, !s.busy) { s.auto = true }
            Action("手动录入", Modifier.weight(1f), !s.auto, !s.busy) { s.auto = false }
        }
        Label(if (s.auto) "上传后可预览每件衣服，勾选想加入衣柜的单品。"
            else "整张照片作为一件衣物，适合已有的单品图。", 13, color = Muted, lines = 3)
        Action(if (s.busy) "正在上传…" else if (s.auto) "上传并自动抠图" else "上传原图",
            Modifier.fillMaxWidth(), enabled = !s.busy && preview != null) {
            s.startUpload()
        }
        return
    }
    if (upload.pending()) {
        val total = upload.optInt("total_items")
        Label(if (total > 0) "正在抠图  ${upload.optInt("completed_items")} / $total" else "正在识别照片中的衣服…")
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
        else Label("请选择要加入衣柜的单品", color = Muted)
        drafts.forEach { d ->
            Row(verticalAlignment = middle) {
                Remote(client, d.row.value("image_url"), "单品图", Modifier.size(124.dp))
                Checkbox(d.picked, { d.picked = it }, enabled = !s.busy,
                    colors = CheckboxDefaults.colors(checkedColor = CyanDeep))
                Label("加入衣柜")
            }
            if (d.picked) {
                for ((options, choice) in listOf(slots to d.category, audiences to d.audience)) {
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        options.forEach { (key, name) ->
                            Action(name, Modifier.weight(1f), key == choice, !s.busy) {
                                if (options === slots) d.category = key else d.audience = key
                            }
                        }
                    }
                }
                TextButton(onClick = { d.details = !d.details }) {
                    Label(if (d.details) "收起标签" else "编辑颜色、图案和材质", 13)
                }
                if (d.details) {
                    Field("颜色", d.color) { d.color = it.take(120) }
                    Field("图案", d.pattern) { d.pattern = it.take(120) }
                    Field("材质", d.material) { d.material = it.take(120) }
                }
            }
            HorizontalDivider()
        }
        val picked = drafts.filter { it.picked }
        val ready = picked.all { it.audience in audiences && it.category in slots }
        if (!ready) Label("请选择类别和适用人群", color = Ink)
        if (drafts.isNotEmpty()) Action(if (s.busy) "正在加入衣柜…" else "确认加入衣柜（${picked.size}）", Modifier.fillMaxWidth(),
            enabled = ready && picked.isNotEmpty() && !s.busy) { s.confirm(picked.map { it.data() }) }
    } else Label(upload.value("error").ifBlank { "识别未完成，可改用手动录入" }, color = Ink, lines = 5)
    if (!s.busy) Action("重新选择", Modifier.fillMaxWidth(), false) { s.upload = null; s.photo = null; s.auto = true; s.alert = "" }
}
