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

import android.content.Intent
import android.speech.RecognizerIntent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.platform.LocalDensity

data class Post(val photo: Int, val title: String, val author: String, val count: Int, val ratio: Float, val tag: String)
val posts = listOf(
    Post(R.drawable.look0, "一件酒红皮衣，搭黑裤子刚刚好", "予安", 386, 1.31f, "复古"),
    Post(R.drawable.look1, "灰色短夹克的通勤穿法", "阿屿", 218, 1.52f, "通勤"),
    Post(R.drawable.look2, "米色针织和百褶裙，周末见", "苏禾", 572, 1.47f, "约会"),
    Post(R.drawable.look3, "周末去山里，穿一身松弛的绿", "林野", 142, 1.28f, "户外"),
    Post(R.drawable.look4, "冬天的燕麦色套装", "安禾", 156, 1.43f, "通勤"),
    Post(R.drawable.look5, "下雨天也能穿的冲锋衣", "如一", 104, 1.35f, "户外"),
    Post(R.drawable.look6, "皮衣和阔腿裤，秋日街头", "秋棠", 318, 1.57f, "复古"),
    Post(R.drawable.look7, "长大衣里的同色系叠穿", "子川", 223, 1.6f, "通勤"),
    Post(R.drawable.look8, "周末轻徒步的冲锋衣搭配", "小岑", 139, 1.51f, "户外"),
    Post(R.drawable.look9, "一抹暗红藏在黑大衣里", "其安", 399, 1.45f, "约会")
)
private val avatars = listOf(R.drawable.avatar0, R.drawable.avatar1, R.drawable.avatar2, R.drawable.avatar3)
private val filters = listOf("推荐", "通勤", "约会", "复古", "户外", "配色")

@Composable
fun Community(s: Studio, scroll: ScrollState, category: String, follows: Boolean, query: String,
              filter: (String) -> Unit, follow: (Boolean) -> Unit) {
    val feed = posts.indices.filter { i ->
        val p = posts[i]
        (!follows || i.toString() in s.following) &&
            (category == "推荐" || category == p.tag || (category == "配色" && i in listOf(0, 2, 4, 7, 9))) &&
            ((p.title + p.author + p.tag).contains(query) || (p.tag == "户外" && query.contains("爬山")) ||
                query.contains(p.tag))
    }
    Column {
        Row(Modifier.fillMaxWidth().height(53.dp).padding(horizontal = 8.dp), verticalAlignment = middle,
            horizontalArrangement = Arrangement.SpaceBetween) {
            IconButton({ s.show(Panel.Menu) }) { Glyph(R.drawable.ic_menu, "菜单", 25) }
            Row(horizontalArrangement = Arrangement.spacedBy(35.dp)) {
                listOf(true, false).forEach { tab ->
                    val on = follows == tab
                    Box(Modifier.fillMaxHeight().clickable { follow(tab) }, contentAlignment = Alignment.Center) {
                        Label(if (tab) "关注" else "发现", 18, on, if (on) Ink else Muted)
                        if (on) Box(Modifier.align(Alignment.BottomCenter).padding(bottom = 4.dp)
                            .size(36.dp, 5.dp).lightBar())
                    }
                }
            }
            IconButton({ s.show(Panel.Search) }) { Glyph(R.drawable.ic_search, "搜索穿搭", 24) }
        }
        HorizontalDivider(color = Mist)
        Row(Modifier.fillMaxWidth().height(44.dp).padding(horizontal = 12.dp),
            Arrangement.SpaceBetween, middle) {
            if (query.isNotEmpty()) Label("搜索   $query   ×", 15, true, modifier = Modifier.clickable { filter("推荐") })
            else filters.forEach { name ->
                Label(name, 15, name == category, if (name == category) Ink else Muted,
                    Modifier.clickable { filter(name) }.padding(5.dp))
            }
        }
        if (feed.isEmpty()) {
            Label(if (follows) "在穿搭详情里关注喜欢的作者" else "没有匹配的穿搭，换个关键词试试",
                color = Muted, modifier = Modifier.padding(24.dp))
        }
        Row(Modifier.verticalScroll(scroll).padding(horizontal = 10.dp, vertical = 5.dp), Arrangement.spacedBy(10.dp)) {
            repeat(2) { col ->
                Column(Modifier.weight(1f), Arrangement.spacedBy(6.dp)) {
                    feed.filterIndexed { index, _ -> index % 2 == col }.forEach { i ->
                        val post = posts[i]
                        val liked = i.toString() in s.likes
                        Column(Modifier.fillMaxWidth().clip(round(8)).background(White).clickable {
                            s.detail = i; s.show(Panel.Detail)
                        }) {
                            Image(painterResource(post.photo), null, Modifier.fillMaxWidth().aspectRatio(1f / post.ratio),
                                contentScale = ContentScale.Crop)
                            Label(post.title, 15, modifier = Modifier.padding(start = 9.dp, end = 9.dp, top = 8.dp), lines = 3)
                            Row(Modifier.padding(horizontal = 9.dp).height(45.dp), verticalAlignment = middle) {
                                Image(painterResource(avatars[i % 4]), null, Modifier.size(22.dp).clip(CircleShape))
                                Label(post.author, 12, color = Muted, modifier = Modifier.weight(1f).padding(start = 5.dp))
                                Row(Modifier.fillMaxHeight().clickable { s.like(i) }, verticalAlignment = middle) {
                                    val tint = if (liked) CyanDeep else Muted
                                    Glyph(if (liked) R.drawable.ic_liked else R.drawable.ic_heart, if (liked) "取消点赞" else "点赞", 18, tint)
                                    Label(" " + (post.count + if (liked) 1 else 0), 12, liked, if (liked) Ink else Muted)
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun PostDetail(s: Studio) {
    val i = s.detail
    val p = posts[i]
    val outfit = listOf("${i}t", "${i}b", "${i}s")
    val inner = when (i) {
        6 -> "0i"
        7 -> "4i"
        else -> "${i}i"
    }
    val pieces = (outfit + inner).mapNotNull { s.community[it] }
    Image(painterResource(p.photo), p.title, Modifier.fillMaxWidth().height(
        with(LocalDensity.current) { LocalWindowInfo.current.containerSize.height.toDp() * .40f }
    ).clip(round(14)), contentScale = ContentScale.Fit)
    Label(p.title, 18, true, lines = 2)
    Label("点单品试穿 · 只替换对应部位", 13, color = Muted)
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        pieces.forEach { piece ->
            Column(Modifier.weight(1f).clip(round(10)).clickable(enabled = !s.busy) {
                s.tryCommunity(listOf(piece.id))
            }, horizontalAlignment = Alignment.CenterHorizontally) {
                BundledImage("$COMMUNITY/${piece.id}.webp", null, Modifier.fillMaxWidth().aspectRatio(1f)
                    .border(1.dp, Mist, round(10)).padding(5.dp))
                Label(piece.name, 12, modifier = Modifier.padding(vertical = 5.dp), lines = 2)
            }
        }
    }
    Action("试穿整套", Modifier.fillMaxWidth(), enabled = !s.busy) { s.tryCommunity(outfit) }
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Action(if ("$i" in s.following) "已关注" else "关注", Modifier.weight(1f), false) { s.follow(i) }
        Action(if ("$i" in s.favorites) "已收藏" else "收藏整套", Modifier.weight(1f), false) { s.collect(i) }
    }
}

@Composable
fun Search(s: Studio, search: (String) -> Unit) {
    var text by rememberSaveable { mutableStateOf("") }
    val voice = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        it.data?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)?.firstOrNull()?.let { word -> text = word }
    }
    OutlinedTextField(text, { text = it }, Modifier.fillMaxWidth(), singleLine = true,
        colors = fieldColors(), placeholder = { Text("搜索作者、风格或穿搭") },
        trailingIcon = {
            IconButton({
                try {
                    voice.launch(Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                        .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                        .putExtra(RecognizerIntent.EXTRA_LANGUAGE, "zh-CN"))
                } catch (_: android.content.ActivityNotFoundException) { s.alert = "此设备未安装语音识别，请直接输入" }
            }) { Glyph(R.drawable.ic_mic, "语音输入") }
        })
    Action("搜索", Modifier.fillMaxWidth()) { search(text.trim()) }
}

@Composable
fun Library(s: Studio, panel: Panel) {
    when (panel) {
        Panel.Menu -> {
            Label("版本 ${BuildConfig.VERSION_NAME}", 13, color = Muted)
            Action(if (s.api == null) "登录个人衣柜" else s.username, Modifier.fillMaxWidth()) { s.show(Panel.Account) }
            Action("我的收藏", Modifier.fillMaxWidth(), false) { s.show(Panel.Favorites) }
            Action("我的搭配", Modifier.fillMaxWidth(), false) { s.show(Panel.Saved) }
            Label("社区为示例内容，关注、点赞和收藏保存在本机。", 13, color = Muted, lines = 3)
        }
        Panel.Favorites -> {
            if (s.favorites.isEmpty()) Label("点开喜欢的穿搭，选择「收藏整套」", color = Muted)
            s.favorites.forEach { id ->
                val p = posts[id.toInt()]
                Row(Modifier.fillMaxWidth().clickable { s.detail = id.toInt(); s.show(Panel.Detail) }, verticalAlignment = middle) {
                    Image(painterResource(p.photo), null, Modifier.size(72.dp).clip(round(10)), contentScale = ContentScale.Crop)
                    Label(p.title, modifier = Modifier.padding(12.dp), lines = 2)
                }
            }
        }
        Panel.Saved -> {
            if (s.api != null) Action("查看试穿记录", Modifier.fillMaxWidth()) { s.show(Panel.History) }
            if (s.saved.isEmpty()) Label("暂无历史搭配", color = Muted)
            s.saved.forEach { key ->
                val fields = key.split(':')
                val title = if (fields[0] == "demo") "酒红皮衣 · " +
                    (if (fields[1].toBoolean()) "牛仔裤" else "黑阔腿裤") + " · " +
                    (if (fields[2].toBoolean()) "乐福鞋" else "小白鞋")
                else s.garments.filter { it.id in fields }.joinToString(" · ") { it.name }
                Label("$title  ›", modifier = Modifier.fillMaxWidth().clickable { s.restore(key) }.padding(12.dp), lines = 3)
            }
        }
        else -> Unit
    }
}
