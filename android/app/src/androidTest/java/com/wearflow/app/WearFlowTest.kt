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

    @Test fun demoOutfitCanBeSavedAndRecalled() {
        ui.onNodeWithText("一件酒红皮衣，搭黑裤子刚刚好").performClick()
        ui.onNodeWithText("试试这件外套").performScrollTo().performClick()
        ui.waitForIdle()
        val rail = ui.onNode(hasScrollAction())
        rail.performScrollToNode(hasText("黑阔腿裤"))
        ui.onNodeWithText("黑阔腿裤").performClick().assertIsSelected()
        rail.performScrollToNode(hasText("小白鞋"))
        ui.onNodeWithText("小白鞋").performClick().assertIsSelected()
        ui.onNodeWithText("保存搭配").performClick()
        ui.onNodeWithText("换一套").performClick()
        ui.onNodeWithText("我的搭配").performClick()
        ui.onNodeWithText("酒红皮衣 · 黑阔腿裤 · 小白鞋", substring = true).performClick()
        ui.onNodeWithText("已保存").performClick()
        ui.onNodeWithText("保存搭配").assertExists()
    }

    @Test fun wardrobeUsesRightHandRailAndKeepsThePortraitFixed() {
        ui.onNodeWithText("衣柜").performClick()
        ui.onNodeWithText("明天去爬山，穿什么？").assertDoesNotExist()
        ui.onNodeWithContentDescription("搜索与语音输入").assertDoesNotExist()
        val portrait = ui.onNodeWithContentDescription("社区试穿")
        val bounds = portrait.fetchSemanticsNode().boundsInRoot
        val rail = ui.onNode(hasScrollAction())
        assertTrue(rail.fetchSemanticsNode().boundsInRoot.left >= bounds.right)
        rail.performScrollToNode(hasText("小白鞋"))
        ui.onNodeWithText("小白鞋").performClick().assertIsSelected()
        assertEquals(bounds, portrait.fetchSemanticsNode().boundsInRoot)
        ui.onNodeWithText("全部单品").assertIsDisplayed()
        ui.onNodeWithText("换一套").assertIsDisplayed()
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
                    ui.onNodeWithText("换一套").performClick()
                    ui.runOnIdle { assertEquals(slots.keys, studio.outfit.keys) }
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
