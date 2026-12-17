package com.wearflow.app

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CancellationException
import org.json.JSONObject
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalResources
import androidx.compose.ui.graphics.asImageBitmap
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.PorterDuff
import android.graphics.PorterDuffXfermode
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

@Composable
fun BundledImage(path: String, title: String?, modifier: Modifier) {
    val assets = LocalContext.current.assets
    key(path) {
        val bitmap by produceState<android.graphics.Bitmap?>(null) {
            value = withContext(Dispatchers.IO) {
                assets.open(path).use { BitmapFactory.decodeStream(it) }
            }
        }
        val image = bitmap
        if (image == null) Spacer(modifier)
        else Image(image.asImageBitmap(), title, modifier, contentScale = ContentScale.Fit)
    }
}

private val starterKeys = setOf("breton", "sage", "indigo", "sand", "graphite", "chalk")

private fun JSONObject.layerModel() = if (value("pose") == STANDING) "young-man" else value("id")

private fun Piece.starterKey(model: JSONObject): String? {
    val path = layers?.value(model.value("image_url")) ?: return null
    val file = path.substringAfterLast('/')
    val key = file.removePrefix("${model.layerModel()}-").removeSuffix(".webp")
    return key.takeIf { it in starterKeys && (path == "/starter/v1/$file" || path == "/starter/$COMMUNITY/$file") }
}

@Composable
fun Wardrobe(s: Studio) {
    Column(Modifier.fillMaxSize().background(White).padding(horizontal = 16.dp)) {
        BoxWithConstraints(Modifier.fillMaxWidth()) {
            val compact = maxWidth < 304.dp * LocalDensity.current.fontScale
            Column {
                Row(Modifier.fillMaxWidth().heightIn(min = 60.dp), verticalAlignment = middle) {
                    Label("我的衣柜", 23, true, modifier = Modifier.weight(1f))
                    if (!compact) WardrobeLinks(s)
                    Row(Modifier.clickable { s.show(Panel.Upload) }.padding(vertical = 7.dp)
                        .border(1.dp, Cyan, CircleShape).background(CyanWash, CircleShape)
                        .padding(horizontal = 10.dp, vertical = 7.dp),
                        verticalAlignment = middle, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                        Glyph(R.drawable.ic_add, null, 18, CyanDeep)
                        Label("添加衣服", 14, true)
                    }
                }
                if (compact) Row { WardrobeLinks(s) }
            }
        }
        Box(Modifier.weight(1f).fillMaxWidth()) {
            // Keep the light behind the cutout so that it never tints a garment.
            if (s.result?.value("result_url").isNullOrBlank()) {
                Spacer(Modifier.matchParentSize().offset(x = (-16).dp).padding(end = 50.dp).studioLight())
            }
            // Offset the subject slightly to leave the floating controls clear of the model.
            Column(Modifier.fillMaxSize().padding(end = 66.dp, bottom = 8.dp),
                horizontalAlignment = Alignment.CenterHorizontally) {
                Box(Modifier.weight(1f).fillMaxWidth().clipToBounds(), contentAlignment = Alignment.Center) {
                    LivePortrait(s)
                }
                Row(horizontalArrangement = Arrangement.Center, verticalAlignment = middle) {
                    Row(Modifier.height(48.dp).clickable { s.show(Panel.Models) }.padding(horizontal = 8.dp),
                        verticalAlignment = middle, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        Glyph(R.drawable.ic_person, "切换试穿形象", 18, CyanDeep)
                        Label("切换模特", 13)
                    }
                    if (s.api != null) TryOnAction(s)
                }
            }
            GarmentRail(s, Modifier.align(Alignment.CenterEnd).width(76.dp).fillMaxHeight())
        }
    }
}

@Composable
private fun WardrobeLinks(s: Studio) {
    Label("收藏", modifier = Modifier.clickable { s.show(Panel.Favorites) }.padding(horizontal = 6.dp, vertical = 10.dp))
    Label("我的搭配", modifier = Modifier.clickable { s.show(Panel.Saved) }.padding(horizontal = 6.dp, vertical = 10.dp))
}

@Composable
private fun TryOnAction(s: Studio) {
    if (s.chosen.any { it.localOnly }) {
        Label("本机预览", 13, color = Muted)
        return
    }
    val status = s.result?.value("status")
    val label = when (status) {
        "failed", "uncertain" -> "重新试穿"
        "queued", "processing" -> if (s.busy) "生成中…" else "继续查询"
        "succeeded" -> "返回预览"
        else -> "生成试穿"
    }
    TextButton(enabled = !s.busy && s.outfit.isNotEmpty(),
        onClick = { if (status == "succeeded") s.result = null else s.generate() }) {
        Label(label, 13, true, if (!s.busy && s.outfit.isNotEmpty()) Ink else Muted)
    }
}

@Composable
private fun GarmentRail(s: Studio, modifier: Modifier) {
    var selected by rememberSaveable(s.api, s.model) { mutableStateOf<ClothingGroup?>(null) }
    val categories = rememberLazyListState()
    val itemsState = key(selected) { rememberLazyListState() }
    LaunchedEffect(s.newGarment) {
        val newPiece = s.newGarment ?: return@LaunchedEffect
        if (selected == newPiece.group) itemsState.requestScrollToItem(0)
        else selected = newPiece.group
        s.newGarment = null
    }
    val group = selected
    BackHandler(group != null && s.panel == null) { selected = null }
    if (group == null) {
        BoxWithConstraints(modifier) {
            val height = (maxHeight / ClothingGroup.entries.size).coerceIn(54.dp, 102.dp)
            val size = (height * .5f).coerceAtMost(44.dp)
            LazyColumn(Modifier.fillMaxSize(), state = categories,
                verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
                items(ClothingGroup.entries) { entry ->
                    Column(Modifier.fillMaxWidth().heightIn(min = height).clickable { selected = entry },
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(3.dp, Alignment.CenterVertically)) {
                        Icon(painterResource(entry.icon), null, Modifier.size(size), tint = Ink)
                        Label(entry.title, 13)
                    }
                }
            }
        }
        return
    }

    val pieces = s.available.filter { it.group == group }
    Column(modifier, horizontalAlignment = Alignment.CenterHorizontally) {
        IconButton(onClick = { selected = null }) {
            Glyph(R.drawable.ic_back, "返回分类", 23, CyanDeep)
        }
        Label(group.title, 14, true)
        LazyColumn(Modifier.weight(1f).fillMaxWidth(), state = itemsState, contentPadding = PaddingValues(vertical = 18.dp),
            horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(20.dp)) {
            items(pieces, key = { it.id }) { piece ->
                PieceTile(s, piece, Modifier.fillMaxWidth()) { s.wear(piece) }
            }
            if (pieces.isEmpty()) {
                item { Label("暂无单品", 12, color = Muted) }
            }
        }
        if (s.api != null) TextButton(onClick = { s.show(Panel.Closet) }) { Label("管理", 13) }
    }
}

// Only a layer for the exact installed pose may mask the original outfit.
private fun Piece.bundledPath(model: JSONObject): String? {
    val key = communityKey ?: starterKey(model) ?: return null
    val file = "${model.layerModel()}-$key.webp"
    val path = layers?.value(model.value("image_url"))
    if (path == "/starter/$COMMUNITY/$file") return "$COMMUNITY/$file"
    if (path == "/starter/v1/$file" && model.value("pose") == STANDING) return "v1/$file"
    return null
}

@Composable
private fun PortraitBase(res: Int, model: JSONObject, slots: List<String>) {
    val resources = LocalResources.current
    val id = model.value("id")
    val title = model.value("name")
    val standingWoman = model.value("pose") == STANDING && id == "young-woman"
    if (slots.isEmpty() && !standingWoman) {
        Image(painterResource(res), title, Modifier.fillMaxSize())
        return
    }
    val base by produceState<Bitmap?>(null, id, standingWoman, slots) {
        value = withContext(Dispatchers.Default) {
            val options = BitmapFactory.Options().apply { inMutable = true }
            val portrait = if (standingWoman) resources.assets.open("$STANDING/cutout.webp").use {
                BitmapFactory.decodeStream(it, null, options)!!
            } else BitmapFactory.decodeResource(resources, res, options)
            val canvas = Canvas(portrait)
            val keep = Paint().apply { xfermode = PorterDuffXfermode(PorterDuff.Mode.DST_IN) }
            for (slot in slots) {
                val prefix = when {
                    standingWoman && slot in listOf("tee", "top") -> "$STANDING/$id"
                    standingWoman -> "$COMMUNITY/young-man"
                    else -> "$COMMUNITY/$id"
                }
                val mask = resources.assets.open("$prefix-keep-$slot.webp").use { BitmapFactory.decodeStream(it) }
                canvas.drawBitmap(mask, 0f, 0f, keep)
            }
            portrait
        }
    }
    base?.let { Image(it.asImageBitmap(), title, Modifier.fillMaxSize()) }
}

@Composable
private fun LivePortrait(s: Studio) {
    val client = s.api ?: return
    val model = s.active ?: return
    val url = model.value("image_url")
    val result = s.result?.value("result_url").orEmpty()
    if (result.isNotEmpty()) {
        Remote(client, result, model.value("name"), Modifier.fillMaxSize(), 1600)
        return
    }
    // Only substitute a transparent cutout for a known versioned studio pose.
    // A replacement model photo needs its own original canvas and preview layers.
    val bundled = model.value("pose") == STANDING || s.garments.any { it.starterKey(model) != null }
    val portrait = when {
        !bundled -> null
        s.model == "young-man" -> R.drawable.young_man
        s.model == "young-woman" -> R.drawable.young_woman
        else -> null
    }
    BoxWithConstraints(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) {
        val h = minOf(maxHeight, maxWidth * 2.25f)
        val canvas = if (portrait == null) Modifier.fillMaxSize() else Modifier.requiredSize(h * 2 / 3, h)
        Box(canvas) {
            val selected = s.chosen.reversed()
            val paths = selected.mapNotNull { piece ->
                piece.bundledPath(model)?.let { piece.slot to it }
            }.toMap()
            if (portrait == null) Remote(client, url, model.value("name"), Modifier.fillMaxSize(), 1600)
            else key(portrait) {
                val masks = paths.mapNotNull { (slot, path) ->
                    when {
                        path.startsWith("v1/") && s.model == "young-woman" && slot == "top" -> "tee"
                        path.startsWith("v1/") -> null
                        path.endsWith("-2s.webp") && "bottom" !in s.outfit -> "boots"
                        else -> slot
                    }
                }
                PortraitBase(portrait, model, masks)
            }
            selected.forEach { piece ->
                val path = paths[piece.slot]
                if (path != null) {
                    val skirtWithBoots = piece.communityKey == "2b" && paths["shoes"]?.endsWith("-2s.webp") == true
                    val file = if (skirtWithBoots) "$COMMUNITY/${model.layerModel()}-skirt-boots.webp" else path
                    BundledImage(file, piece.name, Modifier.fillMaxSize())
                } else {
                    key(client, url, piece.id) { Layer(client, model, piece) { s.clearAccount() } }
                }
            }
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
    else Label("${slots[piece.slot]} · $status", 11, color = White, modifier = Modifier.align(Alignment.BottomCenter)
        .padding(bottom = (6 + slots.keys.indexOf(piece.slot) * 32).dp)
        .background(Ink.copy(.6f), CircleShape).clickable(status.contains("重试")) {
            status = "准备预览中…"; attempt++
        }.padding(6.dp))
}

@Composable
private fun Tile(name: String, on: Boolean, modifier: Modifier, click: () -> Unit, image: @Composable () -> Unit) {
    Column(modifier.semantics { selected = on }.clickable(onClick = click), horizontalAlignment = Alignment.CenterHorizontally) {
        Box(Modifier.fillMaxWidth().aspectRatio(1f).clip(round(10)).background(White)
            .border(1.5.dp, if (on) Cyan else Color.Transparent, round(10)).padding(5.dp)) {
            image()
            if (on) Box(Modifier.align(Alignment.TopEnd).size(17.dp).background(CyanDeep, CircleShape),
                contentAlignment = Alignment.Center) { Label("✓", 11, true, White) }
        }
        Label(name, 12, on, modifier = Modifier.padding(top = 4.dp), lines = 2)
    }
}

@Composable
private fun PieceTile(s: Studio, p: Piece, modifier: Modifier, click: () -> Unit) {
    val key = s.active?.let { p.starterKey(it) }
    val label = when (key) {
        "graphite" -> "石墨灰休闲鞋"
        "chalk" -> "米白休闲鞋"
        else -> p.name
    }
    Tile(label, p.id in s.outfit.values, modifier, click) {
        when {
            p.communityKey?.let { it in s.community } == true ->
                BundledImage("$COMMUNITY/${p.communityKey}.webp", null, Modifier.fillMaxSize())
            key != null -> BundledImage("$COMMUNITY/$key.webp", null, Modifier.fillMaxSize())
            else -> Remote(checkNotNull(s.api), p.image, null, Modifier.fillMaxSize())
        }
    }
}

@Composable
private fun GroupPicker(piece: Piece, changed: (ClothingGroup) -> Unit) {
    var expanded by remember(piece.id) { mutableStateOf(false) }
    Box {
        TextButton(onClick = { expanded = true }) {
            Label(piece.group.title)
            Glyph(R.drawable.ic_next, "修改分类", 14)
        }
        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }, containerColor = White) {
            ClothingGroup.entries.forEach { entry ->
                DropdownMenuItem(text = { Label(entry.title, bold = entry == piece.group) }, onClick = {
                    expanded = false
                    changed(entry)
                })
            }
        }
    }
}

@Composable
fun Closet(s: Studio) {
    var editing by remember { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, middle) {
        Label(if (editing) "所有模特的单品" else s.active?.value("name").orEmpty(), color = Muted)
        TextButton({ editing = !editing }) { Text(if (editing) "完成" else "编辑分类和适用人群") }
    }
    val matches = if (editing) s.garments.filterNot { it.localOnly } else s.available
    if (matches.isEmpty()) Label("没有找到适合当前模特的单品", color = Muted)
    if (editing) {
        Label("分类仅保存在本机，不改变试穿部位。", 13, color = Muted, lines = 2)
        matches.forEach { p ->
            Row(verticalAlignment = middle) {
                Remote(s.api!!, p.image, null, Modifier.size(54.dp))
                Label(p.name, modifier = Modifier.weight(1f).padding(10.dp), lines = 2)
                GroupPicker(p) { s.changeGroup(p, it) }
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
    ClothingGroup.entries.forEach { group ->
        val pieces = matches.filter { it.group == group }
        if (pieces.isNotEmpty()) {
            Label(group.title, 16, true)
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
    s.models.forEach { model ->
        Action(model.value("name"), Modifier.fillMaxWidth(), s.model == model.value("id")) {
            s.selectModel(model); s.show()
        }
    }
}
