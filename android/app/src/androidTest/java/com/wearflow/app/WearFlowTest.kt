package com.wearflow.app

import android.net.Uri
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.test.platform.app.InstrumentationRegistry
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
        ui.onNodeWithText("黑阔腿裤").performClick()
        ui.onNodeWithText("小白鞋").performClick()
        ui.onNodeWithText("保存搭配").performScrollTo().performClick()
        ui.onNodeWithText("换一套").performClick()
        ui.onNodeWithText("我的搭配").performScrollTo().performClick()
        ui.onNodeWithText("酒红皮衣 · 黑阔腿裤 · 小白鞋", substring = true).performClick()
        ui.onNodeWithText("已保存").performScrollTo().performClick()
        ui.onNodeWithText("保存搭配").assertExists()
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
