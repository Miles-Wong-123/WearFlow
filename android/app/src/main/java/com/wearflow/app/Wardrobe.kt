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

import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.BlendMode
import kotlinx.coroutines.CancellationException
import org.json.JSONObject

private val sample = listOf(
    R.drawable.item0 to "酒红皮衣", R.drawable.item1 to "黑色短袖",
    R.drawable.item2 to "牛仔裤", R.drawable.item3 to "黑阔腿裤",
    R.drawable.item5 to "乐福鞋", R.drawable.item6 to "小白鞋"
)
private fun Studio.picks() = listOf(0, 1, if (jeans) 2 else 3, if (loafers) 4 else 5)
private fun Studio.pick(i: Int) {
    if (i in 2..3) jeans = i == 2
    if (i in 4..5) loafers = i == 4
    wardrobe = true
    show()
}

@Composable
fun Wardrobe(s: Studio) {
    BoxWithConstraints(Modifier.fillMaxSize().padding(horizontal = 15.dp)) {
        val width = ((maxWidth - 30.dp) / 4).coerceAtMost(96.dp)
        val height = (maxHeight - width - 242.dp).coerceIn(300.dp, 640.dp)
        Column(Modifier.verticalScroll(rememberScrollState())) {
            Row(Modifier.fillMaxWidth().height(56.dp), verticalAlignment = middle) {
                Label("我的衣柜", if (width < 73.dp) 20 else 23, true, modifier = Modifier.weight(1f))
                Label("收藏", modifier = Modifier.clickable { s.show(Panel.Favorites) }.padding(8.dp))
                Label("我的搭配", modifier = Modifier.clickable { s.show(Panel.Saved) }.padding(8.dp))
                Box(Modifier.size(36.dp).clickable { s.show(if (s.api == null) Panel.Account else Panel.Upload) },
                    contentAlignment = Alignment.Center) { Glyph(R.drawable.ic_add, "添加衣服", 23) }
            }
            Row(Modifier.fillMaxWidth().height(42.dp).clip(CircleShape).background(Mist)
                .clickable { s.show(Panel.Search) }.padding(horizontal = 14.dp), verticalAlignment = middle) {
                Glyph(R.drawable.ic_search, null, 17, Muted)
                Label(if (s.demo) "明天去爬山，穿什么？" else "搜索我的衣物", 14, color = Muted,
                    modifier = Modifier.weight(1f).padding(start = 9.dp))
                Glyph(R.drawable.ic_mic, "搜索与语音输入", 19, Muted)
            }
            Spacer(Modifier.height(12.dp))
            Box(Modifier.fillMaxWidth().height(height).clip(round(14)).background(
                if (s.demo) Brush.verticalGradient(0f to Color(0xFFDACDC3), .73f to Color(0xFFDBCDBD),
                    .9f to Color(0xFFB28B6D), 1f to Color(0xFFD5B69A))
                else Brush.verticalGradient(listOf(Color(0xffe5e0dc), Color(0xffd0c7be))))) {
                if (s.demo) {
                    val look = if (s.jeans) {
                        if (s.loafers) R.drawable.look00 else R.drawable.look01
                    } else if (s.loafers) R.drawable.look10 else R.drawable.look11
                    Image(painterResource(look), "社区试穿", Modifier.fillMaxHeight().aspectRatio(.5f)
                        .align(Alignment.Center), contentScale = ContentScale.FillBounds)
                } else LivePortrait(s)
                Row(Modifier.padding(12.dp).background(Ink.copy(.38f), CircleShape)
                    .padding(horizontal = 9.dp, vertical = 5.dp), verticalAlignment = middle) {
                    Glyph(R.drawable.ic_lock, null, 12, White)
                    Label(" 仅自己可见", 11, color = White)
                }
                Column(Modifier.align(Alignment.TopEnd).padding(12.dp), Arrangement.spacedBy(8.dp)) {
                    if (s.demo) s.picks().forEach { i ->
                        Column(Modifier.width(48.dp).clip(round(7)).background(White)
                            .clickable { s.show(Panel.Closet) }, horizontalAlignment = Alignment.CenterHorizontally) {
                            Image(painterResource(sample[i].first), sample[i].second, Modifier.size(48.dp).padding(3.dp))
                            if (i == 0) Label(" 社区试穿 ", 10, color = White,
                                modifier = Modifier.fillMaxWidth().background(Color(0xff61504a)))
                        }
                    } else s.chosen.forEach { piece ->
                        Remote(s.api!!, piece.image, "移除" + piece.name, Modifier.size(48.dp).clip(round(7))
                            .background(White).clickable { s.wear(piece) }.padding(3.dp))
                    }
                }
                Box(Modifier.align(Alignment.BottomStart).padding(12.dp).size(38.dp).clip(CircleShape)
                    .background(Ink.copy(.42f)).clickable { s.show(Panel.Models) }, contentAlignment = Alignment.Center) {
                    Glyph(R.drawable.ic_person, "切换试穿形象", 19, White)
                }
                if (!s.demo) {
                    val status = s.result?.value("status")
                    val label = when (status) {
                        "failed", "uncertain" -> "重新试穿"
                        "queued", "processing" -> if (s.busy) "生成中…" else "继续查询"
                        "succeeded" -> "返回预览"
                        else -> "生成试穿"
                    }
                    Label(label, 13, true, White, Modifier.align(Alignment.BottomEnd).padding(12.dp)
                        .clip(CircleShape).background(Ink.copy(.62f)).clickable(!s.busy && s.outfit.isNotEmpty()) {
                            if (status == "succeeded") s.result = null else s.generate()
                        }.padding(horizontal = 16.dp, vertical = 10.dp))
                }
            }
            Row(Modifier.height(45.dp), verticalAlignment = middle) {
                Label(if (s.demo) "我的裤子和鞋" else "我的单品", 16, true, modifier = Modifier.weight(1f))
                Row(Modifier.clickable { s.show(Panel.Closet) }.padding(vertical = 10.dp), verticalAlignment = middle) {
                    Label("全部单品  ", 13, color = Muted); Glyph(R.drawable.ic_next, null, 12, Muted)
                }
            }
            if (s.demo) Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween) {
                for (i in 2..5) SampleTile(s, i, Modifier.width(width))
            } else LazyRow(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                items(s.available.size, key = { s.available[it].id }) { i ->
                    PieceTile(s, s.available[i], Modifier.width(width)) { s.wear(s.available[i]) }
                }
            }
            Spacer(Modifier.height(12.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Action("换一套", Modifier.weight(1f), false, icon = R.drawable.ic_shuffle) { s.shuffle() }
                Action(if (s.combination in s.saved) "已保存" else "保存搭配", Modifier.weight(1f),
                    enabled = s.demo || s.outfit.isNotEmpty()) { s.save() }
            }
            Spacer(Modifier.height(12.dp))
        }
    }
}

@Composable
private fun BoxScope.LivePortrait(s: Studio) {
    val client = s.api ?: return
    val model = s.active ?: return
    val url = model.value("image_url")
    val result = s.result?.value("result_url").orEmpty()
    Remote(client, result.ifEmpty { url }, model.value("name"), Modifier.fillMaxSize(), 1600)
    if (result.isEmpty()) {
        s.chosen.reversed().forEach { piece ->
            key(client, url, piece.id) { Layer(client, model, piece) { s.clearAccount() } }
        }
    }
}

@Composable
private fun BoxScope.Layer(client: Api, model: JSONObject, piece: Piece, expired: () -> Unit) {
    var url by remember { mutableStateOf(piece.layers?.value(model.value("image_url")).orEmpty()) }
    var status by remember { mutableStateOf("准备预览中…") }
    var attempt by remember { mutableIntStateOf(0) }
    var retryId by remember { mutableStateOf("") }
    LaunchedEffect(attempt) {
        if (url.isNotBlank()) return@LaunchedEffect
        try {
            val first = if (retryId.isEmpty()) client.request("preview-layers",
                json("model_id" to model.value("id"), "garment_id" to piece.id))
            else client.request("preview-layers/$retryId/retry", JSONObject())
            val layer = client.awaitResult("preview-layers", first)
            retryId = if (layer.optBoolean("can_retry")) layer.value("id") else ""
            url = layer.value("image_url")
            status = if (retryId.isEmpty()) "暂无预览，可生成试穿" else "限流，点此重试"
        } catch (e: CancellationException) { throw e }
        catch (e: Exception) {
            if (e is ApiError && e.code == 401) expired()
            else status = "预览失败，点此重试"
        }
    }
    if (url.isNotEmpty()) Remote(client, url, piece.name, Modifier.fillMaxSize(), 1600)
    else Label("${slots[piece.slot]} · $status", 11, color = White, modifier = Modifier.align(Alignment.BottomStart)
        .padding(start = 8.dp, bottom = (62 + slots.keys.indexOf(piece.slot) * 32).dp)
        .background(Ink.copy(.6f), CircleShape).clickable(status.contains("重试")) {
            status = "准备预览中…"; attempt++
        }.padding(6.dp))
}

@Composable
private fun Tile(name: String, on: Boolean, modifier: Modifier, click: () -> Unit, image: @Composable () -> Unit) {
    Column(modifier.clickable(onClick = click), horizontalAlignment = Alignment.CenterHorizontally) {
        Box(Modifier.fillMaxWidth().aspectRatio(1f).clip(round(11)).background(if (on) White else Mist)
            .border(2.dp, if (on) Rose else Color.Transparent, round(11)).padding(5.dp)) {
            image()
            if (on) Box(Modifier.align(Alignment.TopEnd).size(17.dp).background(Rose, CircleShape),
                contentAlignment = Alignment.Center) { Label("✓", 11, true, White) }
        }
        Label(name, 12, on, modifier = Modifier.padding(top = 4.dp))
    }
}

@Composable
private fun SampleTile(s: Studio, i: Int, modifier: Modifier) {
    Tile(sample[i].second, i in s.picks(), modifier, { s.pick(i) }) {
        Image(painterResource(sample[i].first), null, Modifier.fillMaxSize(),
            colorFilter = if (i in s.picks()) null else ColorFilter.tint(Mist, BlendMode.Modulate))
    }
}

@Composable
private fun PieceTile(s: Studio, p: Piece, modifier: Modifier, click: () -> Unit) {
    Tile(p.name, p.id in s.outfit.values, modifier, click) {
        Remote(s.api!!, p.image, null, Modifier.fillMaxSize())
    }
}

@Composable
fun DemoItems(s: Studio, query: String = "") {
    Label("示例搭配可更换裤子和鞋。登录后可以添加自己的衣服。", 13, color = Muted, lines = 3)
    val list = sample.indices.filter { sample[it].second.contains(query.trim()) }
    if (list.isEmpty()) Label("未找到匹配的单品", color = Muted)
    list.chunked(3).forEach { group ->
        Row(horizontalArrangement = Arrangement.spacedBy(9.dp)) {
            group.forEach { i -> SampleTile(s, i, Modifier.weight(1f)) }
            repeat(3 - group.size) { Spacer(Modifier.weight(1f)) }
        }
    }
    Action(if (s.api == null) "登录个人衣柜" else "回到个人衣柜", Modifier.fillMaxWidth()) {
        if (s.api == null) s.show(Panel.Account) else { s.demo = false; s.show() }
    }
}

@Composable
fun Closet(s: Studio, query: String = "") {
    if (s.demo) { DemoItems(s); return }
    var editing by remember { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, middle) {
        Label(if (editing) "所有模特的单品" else s.active?.value("name").orEmpty(), color = Muted)
        TextButton({ editing = !editing }) { Text(if (editing) "完成" else "编辑适用人群") }
    }
    val matches = (if (editing) s.garments else s.available).filter { (it.name + slots[it.slot]).contains(query.trim()) }
    if (matches.isEmpty()) Label("没有找到适合当前模特的单品", color = Muted)
    if (editing) {
        matches.forEach { p ->
            Row(verticalAlignment = middle) {
                Remote(s.api!!, p.image, null, Modifier.size(54.dp))
                Label(p.name, modifier = Modifier.padding(10.dp), lines = 2)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                audiences.forEach { (key, name) ->
                    Action(name, Modifier.weight(1f), key == p.audience, !s.busy) {
                        if (key != p.audience) s.editAudience(p, key)
                    }
                }
            }
        }
        return
    }
    slots.forEach { (slot, name) ->
        val pieces = matches.filter { it.slot == slot }
        if (pieces.isNotEmpty()) {
            Label(name, 16, true)
            pieces.chunked(3).forEach { group ->
                Row(horizontalArrangement = Arrangement.spacedBy(9.dp)) {
                    group.forEach { p -> PieceTile(s, p, Modifier.weight(1f)) { s.wear(p); s.show() } }
                    repeat(3 - group.size) { Spacer(Modifier.weight(1f)) }
                }
            }
        }
    }
    Action("添加衣服", Modifier.fillMaxWidth()) { s.show(Panel.Upload) }
}

@Composable
fun Models(s: Studio) {
    Action("酒红皮衣 · 示例试穿", Modifier.fillMaxWidth(), s.demo) { s.demo = true; s.show() }
    s.models.forEach { model ->
        Action(model.value("name"), Modifier.fillMaxWidth(), !s.demo && s.model == model.value("id")) {
            s.selectModel(model); s.show()
        }
    }
    Action(if (s.api == null) "登录个人衣柜" else "管理账号", Modifier.fillMaxWidth(), s.api == null) {
        s.show(Panel.Account)
    }
}
