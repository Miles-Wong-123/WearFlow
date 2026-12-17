package com.wearflow.app

import android.net.Uri
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import androidx.lifecycle.ViewModelProvider
import androidx.compose.ui.graphics.asAndroidBitmap
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test
import java.io.File
import java.util.UUID

class WearFlowTest {
    @get:Rule val ui = createAndroidComposeRule<MainActivity>()

    private fun openGroup(title: String) {
        ui.onNode(hasScrollAction()).performScrollToNode(hasText(title))
        ui.onNodeWithText(title).performClick()
        ui.onNodeWithContentDescription("返回分类").assertIsDisplayed()
    }

    @Test fun demoKeepsSelectionsAcrossCategories() {
        ui.onNodeWithText("一件酒红皮衣，搭黑裤子刚刚好").performClick()
        ui.onNodeWithText("试试这件外套").performScrollTo().performClick()
        openGroup("下装")
        ui.onNodeWithText("黑阔腿裤").performClick().assertIsSelected()
        ui.onNodeWithText("小白鞋").assertDoesNotExist()
        ui.onNodeWithContentDescription("返回分类").performClick()
        openGroup("鞋子")
        ui.onNodeWithText("黑阔腿裤").assertDoesNotExist()
        ui.onNodeWithText("小白鞋").performClick().assertIsSelected()
        ui.runOnIdle { ui.activity.onBackPressedDispatcher.onBackPressed() }
        openGroup("下装")
        ui.onNodeWithText("黑阔腿裤").assertIsSelected()
        ui.onNodeWithContentDescription("返回分类").performClick()
        openGroup("鞋子")
        ui.onNodeWithText("小白鞋").assertIsSelected()
    }

    @Test fun wardrobeFloatsCategoriesOverAFixedPortrait() {
        ui.onNodeWithText("衣柜").performClick()
        ui.onNodeWithContentDescription("搜索与语音输入").assertDoesNotExist()
        listOf("换一套", "保存搭配", "全部单品", "小白鞋").forEach { ui.onNodeWithText(it).assertDoesNotExist() }
        ui.onNodeWithText("切换模特").assertIsDisplayed()
        val portrait = ui.onNodeWithContentDescription("社区试穿")
        val bounds = portrait.fetchSemanticsNode().boundsInRoot
        val rail = ui.onNode(hasScrollAction())
        val railBounds = rail.fetchSemanticsNode().boundsInRoot
        assertTrue(railBounds.left > bounds.center.x && railBounds.left < bounds.right)
        for (group in listOf("连衣裙", "外套", "上衣", "下装", "袜子", "鞋子", "饰品")) {
            rail.performScrollToNode(hasText(group))
            ui.onNodeWithText(group).assertIsDisplayed()
        }
        openGroup("饰品")
        ui.onNodeWithText("暂无单品").assertIsDisplayed()
        ui.onNodeWithContentDescription("返回分类").performClick()
        openGroup("鞋子")
        ui.onNodeWithText("小白鞋").performClick().assertIsSelected()
        assertEquals(bounds, portrait.fetchSemanticsNode().boundsInRoot)
        ui.onNodeWithText("切换模特").performClick()
        ui.onNodeWithText("切换试穿形象").assertExists()
    }

    @Test fun guestCanReachAccountFromCloset() {
        ui.onNodeWithText("衣柜").performClick()
        ui.onNodeWithContentDescription("添加衣服").performClick()
        ui.onNodeWithText("我的账号").assertExists()
        ui.onNodeWithText("登录").assertExists()
    }

    @Test fun defaultServiceIsAvailableOverHttps() {
        assumeTrue(InstrumentationRegistry.getArguments().getString("checkServer") == "true")
        assertTrue(DEFAULT_SERVER.startsWith("https://"))
        runBlocking {
            val client = Api(DEFAULT_SERVER)
            assertEquals("ok", client.request("health").getString("status"))
            val failure = runCatching { client.list("garments") }.exceptionOrNull()
            assertEquals(401, (failure as? ApiError)?.code)
        }
    }

    @Test fun fixtureWardrobeSupportsBothStudioModels() {
        val args = InstrumentationRegistry.getArguments()
        assumeTrue(args.getString("fixture") == "true")
        val client = Api("http://127.0.0.1:8093")
        val activity = ui.activity
        val studio = ui.runOnIdle { ViewModelProvider(activity)[Studio::class.java] }
        val prefs = activity.getSharedPreferences("wearflow", 0)
        val previous = prefs.getString("server", null)
        runBlocking {
            client.request("auth/login", json("email" to "owner@example.com",
                "password" to args.getString("fixturePassword")!!))
            try {
                val models = client.list("models")
                val clothes = client.list("garments").filter { it.has("previews") }
                ui.runOnIdle {
                    studio.login(client, json("email" to "owner@example.com", "username" to "内测"),
                        models, clothes)
                }
                for (model in models) {
                    ui.runOnIdle { studio.selectModel(model) }
                    ui.onNodeWithText("生成试穿").assertIsDisplayed()
                    val alternative = ui.runOnIdle {
                        studio.available.first { it.slot == "top" && it.id != studio.outfit["top"] }
                    }
                    openGroup("上衣")
                    ui.onNodeWithText(alternative.name).performClick().assertIsSelected()
                    ui.onNodeWithContentDescription("返回分类").performClick()
                    ui.runOnIdle {
                        assertEquals(slots.keys, studio.outfit.keys)
                        assertEquals(alternative.id, studio.outfit["top"])
                    }
                    ui.onNodeWithContentDescription(model.getString("name")).assertIsDisplayed()
                    val names = ui.runOnIdle { studio.chosen.map { it.name } }
                    ui.waitUntil(8000) {
                        names.all { ui.onAllNodesWithContentDescription(it).fetchSemanticsNodes().isNotEmpty() }
                    }
                    val portrait = ui.onNodeWithContentDescription(model.getString("name")).captureToImage().asAndroidBitmap()
                    assertEquals(android.graphics.Color.WHITE, portrait.getPixel(3, 3))
                    if (args.getString("screens") == "true") {
                        val shot = ui.onRoot().captureToImage().asAndroidBitmap()
                        File(activity.cacheDir, model.getString("id") + ".png").outputStream().use {
                            shot.compress(android.graphics.Bitmap.CompressFormat.PNG, 100, it)
                        }
                    }
                }
                val top = ui.runOnIdle { studio.chosen.first { it.slot == "top" } }
                try {
                    ui.runOnIdle {
                        studio.changeGroup(top, ClothingGroup.Coat)
                        studio.login(client, json("email" to "owner@example.com", "username" to "内测"),
                            models, clothes)
                    }
                    openGroup("外套")
                    ui.onNodeWithText(top.name).assertIsDisplayed()
                    ui.runOnIdle { assertEquals("top", studio.garments.first { it.id == top.id }.slot) }
                } finally {
                    ui.runOnIdle { studio.changeGroup(top, top.group) }
                }
            } finally {
                prefs.edit().putString("server", previous).apply()
                client.request("auth/logout", json())
            }
        }
    }

    // Explicit opt-in only. The disposable local test server replaces the paid AI provider.
    @Test fun fixtureLoginUploadConfirmAndTryOn() {
        val args = InstrumentationRegistry.getArguments()
        assumeTrue(args.getString("fixture") == "true")
        val client = Api("http://127.0.0.1:8093")
        val context = ui.activity.applicationContext
        runBlocking {
            client.request("auth/login", json("email" to "owner@example.com",
                "password" to args.getString("fixturePassword")!!))
            val model = client.list("models").first()
            val initial = client.list("garments")
            val piece = initial.first { it.has("previews") }.piece()
            val layer = piece.layers!!.getString(model.getString("image_url"))
            assertEquals(1152, client.image(layer, 1600).height)
            val file = File(context.cacheDir, "fixture.webp")
            context.resources.openRawResource(R.drawable.item0).use { src ->
                file.outputStream().use { src.copyTo(it) }
            }
            val first = client.upload(context.contentResolver, Uri.fromFile(file), "auto", model.getString("id"))
            val upload = client.awaitResult("uploads", first)
            assertEquals("ready", upload.value("status"))
            val candidate = upload.getJSONArray("candidates").getJSONObject(0)
            val saved = client.request("uploads/${upload.value("id")}/confirm", json("items" to JSONArray().put(candidate)))
            val item = saved.getJSONArray("garments").getJSONObject(0).piece()
            assertTrue(item.fits(model.getString("id")))
            assertEquals(initial.size + 1, client.list("garments").size)
            val body = json("items" to mapOf(item.slot to item.id), "model_id" to model.getString("id"),
                "operation_key" to UUID.randomUUID().toString())
            val result = client.awaitResult("tryons", client.request("tryons", body))
            assertEquals("succeeded", result.value("status"))
            assertEquals(result.value("id"), client.request("tryons", body).value("id"))
            assertTrue(client.list("tryons").any { it.value("id") == result.value("id") })
            client.request("auth/logout", json())
            file.delete()
        }
    }
}
