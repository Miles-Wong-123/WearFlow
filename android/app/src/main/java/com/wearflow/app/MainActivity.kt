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

import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.viewmodel.compose.viewModel
import kotlinx.coroutines.CancellationException

val Ink = Color.Black
val Muted = Ink.copy(alpha = .62f)
val Mist = Ink.copy(alpha = .09f)
val White = Color.White
val middle = Alignment.CenterVertically
fun round(radius: Int) = RoundedCornerShape(radius.dp)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(statusBarStyle = androidx.activity.SystemBarStyle.light(0, 0),
            navigationBarStyle = androidx.activity.SystemBarStyle.light(0, 0))
        setContent {
            MaterialTheme(colorScheme = lightColorScheme(
                primary = Ink, onPrimary = White, primaryContainer = Ink, onPrimaryContainer = White,
                secondary = Ink, onSecondary = White, secondaryContainer = White, onSecondaryContainer = Ink,
                tertiary = Ink, onTertiary = White, background = White, onBackground = Ink,
                surface = White, onSurface = Ink, surfaceTint = Ink, surfaceVariant = White,
                surfaceContainerLow = White, surfaceContainerHigh = White, onSurfaceVariant = Muted,
                outline = Muted, outlineVariant = Mist, error = Ink, onError = White,
                inverseSurface = Ink, inverseOnSurface = White, inversePrimary = White
            )) {
                WearFlow(viewModel())
            }
        }
    }
}

@Composable
fun Label(value: String, size: Int = 14, bold: Boolean = false, color: Color = Ink,
          modifier: Modifier = Modifier, lines: Int = 1) {
    Text(value, modifier, color, fontSize = size.sp, fontWeight = if (bold) FontWeight.Bold else FontWeight.Normal,
        maxLines = lines, overflow = TextOverflow.Ellipsis, lineHeight = (size * 1.42).sp)
}

@Composable
fun Glyph(icon: Int, title: String?, size: Int = 22, color: Color = Ink) {
    Icon(painterResource(icon), title, Modifier.size(size.dp), tint = color)
}

@Composable
fun Action(title: String, modifier: Modifier = Modifier, primary: Boolean = true,
           enabled: Boolean = true, icon: Int? = null, click: () -> Unit) {
    val tint = if (enabled) Ink else Muted
    val highlighted = primary && enabled
    Row(modifier.heightIn(min = 46.dp).clip(CircleShape).background(if (highlighted) CyanWash else White)
        .border(if (highlighted) 1.5.dp else 1.dp, when {
            highlighted -> Cyan
            enabled -> Ink.copy(.28f)
            else -> Mist
        }, CircleShape)
        .clickable(enabled = enabled, onClick = click).padding(horizontal = 10.dp, vertical = 9.dp),
        verticalAlignment = middle, horizontalArrangement = Arrangement.Center) {
        if (icon != null) { Glyph(icon, null, 18, tint); Spacer(Modifier.width(6.dp)) }
        Label(title, 15, primary, tint)
    }
}

@Composable
fun Remote(client: Api, url: String, title: String?, modifier: Modifier, size: Int = 320) {
    var retry by remember(url) { mutableIntStateOf(0) }
    var failed by remember(url, retry) { mutableStateOf(false) }
    val bitmap by produceState<android.graphics.Bitmap?>(null, client, url, retry) {
        value = null
        try { value = client.image(url, size) }
        catch (e: CancellationException) { throw e }
        catch (_: Exception) { failed = true }
    }
    Box(modifier, contentAlignment = Alignment.Center) {
        bitmap?.let { Image(it.asImageBitmap(), title, Modifier.fillMaxSize(), contentScale = ContentScale.Fit) }
        if (failed) Label("重载", 12, color = Ink, modifier = Modifier.clickable { retry++ })
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun WearFlow(s: Studio) {
    val context = LocalContext.current
    LaunchedEffect(s.notice) {
        if (s.notice.isNotBlank()) {
            Toast.makeText(context, s.notice, Toast.LENGTH_SHORT).show()
            s.notice = ""
        }
    }
    if (s.api == null) {
        LoginScreen(s)
        return
    }
    val feedState = rememberScrollState()
    var category by rememberSaveable { mutableStateOf("推荐") }
    var follows by rememberSaveable { mutableStateOf(false) }
    var query by rememberSaveable { mutableStateOf("") }
    LaunchedEffect(category, follows, query) { feedState.scrollTo(0) }
    BackHandler(s.tab != Tab.Community && s.panel == null) { s.tab = Tab.Community }
    Column(Modifier.fillMaxSize().background(White).safeDrawingPadding()) {
        if (s.busy) LinearProgressIndicator(Modifier.fillMaxWidth().height(2.dp), color = Cyan, trackColor = CyanWash)
        if (s.alert.isNotBlank() && s.panel == null) {
            Label(s.alert + "  ×", 13, color = Ink, modifier = Modifier.clickable { s.alert = "" }.padding(8.dp), lines = 3)
        }
        Box(Modifier.weight(1f).fillMaxWidth()) {
            when (s.tab) {
                Tab.Wardrobe -> Wardrobe(s)
                Tab.Profile -> Profile(s)
                Tab.Community -> Community(s, feedState, category, follows, query,
                    { category = it; query = "" }, { follows = it; category = "推荐"; query = "" })
            }
        }
        HorizontalDivider(color = Mist)
        Row(Modifier.height(57.dp)) {
            Tab.entries.forEach { tab ->
                val selected = s.tab == tab
                Box(Modifier.weight(1f).fillMaxHeight().clickable { s.tab = tab },
                    contentAlignment = Alignment.Center) {
                    if (selected) Spacer(Modifier.align(Alignment.TopCenter).offset(y = (-5).dp)
                        .fillMaxWidth(.66f).height(10.dp).lightBar())
                    Row(verticalAlignment = middle) {
                        Glyph(tab.icon, null, 23,
                            if (selected) CyanDeep else Muted)
                        Spacer(Modifier.width(7.dp))
                        Label(tab.title, 17, selected, if (selected) Ink else Muted)
                    }
                }
            }
        }
    }
    s.panel?.let { panel ->
        ModalBottomSheet(onDismissRequest = { s.show() }, sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
            containerColor = White, dragHandle = null) {
            key(panel) {
                Column(Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(18.dp),
                    verticalArrangement = Arrangement.spacedBy(13.dp)) {
                    Spacer(Modifier.align(Alignment.CenterHorizontally).size(80.dp, 4.dp).lightBar())
                    Row(verticalAlignment = middle) {
                        Label(when (panel) {
                            Panel.EditName -> "修改用户名"
                            Panel.Closet -> "全部单品"
                            Panel.Models -> "切换试穿形象"
                            Panel.Upload -> "添加衣服"
                            Panel.Detail -> posts[s.detail].author
                            Panel.Saved -> "我的搭配"
                            Panel.Favorites -> "我的收藏"
                            Panel.History -> "试穿记录"
                            Panel.Search -> "搜索穿搭"
                        }, 21, true, modifier = Modifier.weight(1f))
                        Label("关闭", color = Muted, modifier = Modifier.clickable { s.show() }.padding(8.dp))
                    }
                    if (s.alert.isNotBlank()) Label(s.alert, 14, color = Ink, lines = 5)
                    when (panel) {
                        Panel.Detail -> PostDetail(s)
                        Panel.Closet -> Closet(s)
                        Panel.Models -> Models(s)
                        Panel.Upload -> Upload(s)
                        Panel.EditName -> EditName(s)
                        Panel.History -> History(s)
                        Panel.Search -> Search(s) { query = it; follows = false; category = "推荐"; s.show() }
                        else -> Library(s, panel)
                    }
                    Spacer(Modifier.height(6.dp))
                }
            }
        }
    }
}
