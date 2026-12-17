# WearFlow 安卓客户端

用 Android Studio 打开仓库的 `android/` 目录，等待 Gradle 同步，选择 **app** 和模拟器，点击 **Run ▶**。使用 Kotlin、Jetpack Compose、OkHttp 和原有 `/api/v1`，支持 Android 9 及以上。编译需 SDK 37（平台包 37.0）、Build Tools 36 和 Android Studio 自带的 JDK。

## 第一次打开

- 社区使用产品设计稿中的本地示例。点第一件酒红皮衣进入试穿，也可直接点底栏「衣柜」。牛仔裤、黑阔腿裤、乐福鞋和小白鞋有四种预设组合。
- 通过「衣柜 → ＋」或「社区 → 菜单」登录。登录页填写服务器根地址，不带 /api/v1。登录后显示该账号的单品，点人物左下角切换两位平台模特。再次点已选单品可移除，点「全部单品」可编辑适用人群。
- 点「＋」拍照或从相册选择，选择自动识别抠图或手动录入，核对分类和标签再入库。个人单品准备预览和生成精细图可能产生模型费用。点「我的搭配 → 查看试穿记录」查看或下载历史结果。
- 登录状态只在当前进程保留。收藏、关注、点赞和保存的搭配按访客或账号保存在本机。社区没有联网发布、个性化推荐或本人照片试穿。搜索按本地关键词匹配，语音输入需设备提供识别服务。

## 连接后端

已部署的服务使用可信 HTTPS 地址。通过「登录」连接与网页相同的服务器和账号，才能看到同一衣柜。千问及邮件配置都留在服务器上。

本机调试先按[根目录说明](../README.md)启动后端，默认端口 8000，启动模拟器后在仓库根目录运行：

```sh
./android/local.sh
```

脚本通过 adb reverse 连接本机端口，构建并启动 App。登录页使用 `http://127.0.0.1:8000`。模拟器重启后需再次转发。若已用 Android Studio 运行，只需执行 `adb reverse tcp:8000 tcp:8000`。连接多个设备时设置 ANDROID_SERIAL。仅允许本机回环地址使用 HTTP，以匹配后端的 Cookie 安全设置。

## 构建与验证

在 android 目录执行 `./gradlew :app:assembleDebug :app:lintDebug`。APK 在 `app/build/outputs/apk/debug/app-debug.apk`。连接测试模拟器后运行 `./gradlew :app:connectedDebugAndroidTest` 检查访客流程。

要验证接口，在仓库根目录启动临时测试服务，沿用后端测试的独立数据库 schema、内存图片存储与测试账号。AI 和邮件返回由测试替身提供。需要本机 db 已启动、web 镜像与代码同步。

```sh
docker compose run --rm --no-deps -T -p 127.0.0.1:8093:8093 \
  -v "$PWD/tests:/checks:ro" -v "$PWD/android/fixture.py:/server.py:ro" \
  -e PYTHONPATH=/app:/checks web python /server.py
```

另开终端，设置 FIXTURE_PASSWORD 为 tests/test_backend_workflow.py 中 create_account 的模拟密码后运行：

```sh
adb reverse tcp:8093 tcp:8093
cd android
./gradlew :app:connectedDebugAndroidTest \
  -Pandroid.testInstrumentationRunnerArguments.fixture=true \
  -Pandroid.testInstrumentationRunnerArguments.fixturePassword="$FIXTURE_PASSWORD"
adb reverse --remove tcp:8093
```

结束时停止临时服务，清理本次测试 schema。请使用专门的测试模拟器。

## 团队打包

推送安卓相关变更到 feat 分支、dev 或 main 后，GitHub Actions 的 Android APK 任务会生成调试包，成功后在该次运行的 Artifacts 下载。也可手动触发。调试包签名可能随构建环境变化，不保证覆盖安装。需要保留本地收藏时请使用同一台开发机签名。正式发布前再配置固定的发布签名，密钥不能提交到仓库。
