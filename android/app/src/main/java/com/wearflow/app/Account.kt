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

import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import kotlinx.coroutines.delay
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.ui.platform.LocalContext

@Composable
fun fieldColors() = OutlinedTextFieldDefaults.colors(
    focusedBorderColor = CyanDeep, cursorColor = CyanDeep, unfocusedBorderColor = Ink.copy(.32f)
)

@Composable
fun Field(label: String, value: String, secret: Boolean = false, update: (String) -> Unit) {
    OutlinedTextField(value, update, Modifier.fillMaxWidth(), label = { Text(label) }, singleLine = true,
        colors = fieldColors(),
        visualTransformation = if (secret) PasswordVisualTransformation() else VisualTransformation.None,
        keyboardOptions = KeyboardOptions(keyboardType = if (secret) KeyboardType.Password else KeyboardType.Text))
}

@Composable
fun Account(s: Studio) {
    val current = s.api
    if (current != null) {
        Label(s.username, 17, true)
        Label(current.base.toString(), color = Muted)
        Action("同步个人衣柜", Modifier.fillMaxWidth(), enabled = !s.busy) {
            s.runTask {
                s.refreshGarments(current.list("garments").map { it.piece() })
                s.select(s.chosen.associate { it.slot to it.id })
                s.demo = false
                s.wardrobe = true
                s.show()
            }
        }
        Action("退出登录", Modifier.fillMaxWidth(), false, !s.busy) {
            s.runTask {
                try { current.request("auth/logout", json()) } finally { s.clearAccount() }
            }
        }
        return
    }
    var mode by rememberSaveable { mutableStateOf("登录") }
    var email by rememberSaveable { mutableStateOf("") }
    var name by rememberSaveable { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var code by remember { mutableStateOf("") }
    var cooldown by rememberSaveable { mutableIntStateOf(0) }
    LaunchedEffect(cooldown) { if (cooldown > 0) { delay(1000); cooldown-- } }
    Label(if (s.panel == Panel.Upload) "先登录个人衣柜，接着拍照或从相册选图，自动抠出衣服。"
        else "登录后可同步已有衣物，使用自动抠图和 AI 试穿。", color = Muted, lines = 3)
    var expanded by rememberSaveable { mutableStateOf(s.server != DEFAULT_SERVER) }
    if (expanded) {
        Field("服务器地址", s.server) { s.server = it }
        TextButton(onClick = { s.server = DEFAULT_SERVER; expanded = false }) { Text("恢复默认服务器") }
    } else {
        TextButton(onClick = { expanded = true }) { Text("使用 WearFlow 服务器 · 更改") }
    }
    Field("邮箱", email) { email = it }
    if (mode == "注册") Field("用户名（选填）", name) { name = it }
    Field(if (mode == "登录") "密码" else "新密码（至少 8 位）", password, true) { password = it }
    if (mode != "登录") {
        Field("邮箱验证码", code) { code = it.filter(Char::isDigit).take(6) }
        Action(if (cooldown > 0) "${cooldown} 秒后重发" else "发送验证码", Modifier.fillMaxWidth(), false,
            !s.busy && cooldown == 0 && email.isNotBlank()) {
            s.runTask {
                Api(s.server).request(if (mode == "注册") "auth/code" else "auth/reset-code", json("email" to email.trim()))
                cooldown = 60
                s.notice = "请查看邮箱验证码"
            }
        }
    }
    Action(mode, Modifier.fillMaxWidth(), enabled = !s.busy && email.isNotBlank() && password.isNotEmpty()) {
        s.runTask {
            val client = Api(s.server)
            val credentials = json("email" to email.trim(), "password" to password)
            if (mode != "登录") {
                val data = json("email" to email.trim(), "password" to password, "code" to code)
                if (mode == "注册") client.request("auth/register", data.put("username", name.trim()))
                else client.request("auth/reset-password", data)
                mode = "登录"
            }
            val user = client.request("auth/login", credentials)
            s.login(client, user, client.list("models"), client.list("garments"))
        }
    }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        (listOf("登录", "注册", "重置密码") - mode).forEach {
            Action(it, Modifier.weight(1f), false, !s.busy) { mode = it; code = ""; password = ""; s.alert = "" }
        }
    }
    if (expanded) Label("本机调试用 127.0.0.1 和端口转发。远程连接请填可信的 HTTPS 地址。", 12, color = Muted, lines = 3)
}

@Composable
fun History(s: Studio) {
    val client = s.api ?: return
    val resolver = LocalContext.current.contentResolver
    var download by rememberSaveable { mutableStateOf("") }
    val save = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("image/png")) { uri ->
        if (uri != null && download.isNotBlank()) s.runTask {
            client.download(resolver, uri, download)
            s.notice = "已保存试穿图"
        }
    }
    var loading by remember { mutableStateOf(true) }
    LaunchedEffect(client) {
        try {
            do {
                s.history = client.list("tryons")
                loading = false
                if (s.history.none { it.pending() }) break
                delay(2200)
            } while (true)
        } catch (e: ApiError) {
            if (e.code == 401) s.clearAccount()
            s.alert = e.hint()
        } catch (e: kotlinx.coroutines.CancellationException) { throw e }
        catch (e: Exception) { s.alert = e.hint() }
        finally { loading = false }
    }
    if (loading) LinearProgressIndicator(Modifier.fillMaxWidth(), color = Cyan, trackColor = CyanWash)
    else if (s.history.isEmpty()) Label("还没有生成过试穿图", color = Muted)
    s.history.forEach { job ->
        val status = when (job.value("status")) {
            "succeeded" -> "已完成"
            "processing", "queued" -> "生成中"
            "uncertain" -> "待确认"
            else -> "生成失败"
        }
        Row(Modifier.fillMaxWidth().clickable {
            s.demo = false
            s.model = job.value("model_id")
            val ids = job.getJSONObject("items")
            s.select(s.available.filter { ids.value(it.slot) == it.id }.associate { it.slot to it.id })
            s.result = job
            s.wardrobe = true
            s.show()
        }, verticalAlignment = middle) {
            Remote(client, job.value("result_url").ifEmpty { job.value("model_url") },
                null, Modifier.size(86.dp, 114.dp).clip(round(12)))
            Column(Modifier.padding(12.dp)) {
                Label(job.value("model_name") + " · " + status, 15, true)
                Label(job.value("created_at").take(10), color = Muted)
                if (job.value("download_url").isNotBlank()) {
                    TextButton(onClick = {
                        download = job.value("download_url")
                        save.launch("WearFlow-${job.value("id")}.png")
                    }, enabled = !s.busy) { Text("下载图片") }
                }
                if (job.value("error").isNotBlank()) Label(job.value("error"), 12, color = Ink, lines = 3)
            }
        }
    }
}
