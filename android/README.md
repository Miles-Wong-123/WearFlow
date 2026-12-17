# WearFlow 安卓客户端

用 Android Studio 打开仓库的 `android/` 目录，等待 Gradle 同步，选择 **app** 和模拟器，点击 **Run ▶**。使用 Kotlin、Jetpack Compose、OkHttp 和原有 `/api/v1`，支持 Android 9 及以上。编译需 SDK 37（平台包 37.0）、Build Tools 36 和 Android Studio 自带的 JDK。

## 第一次打开

- 社区的 10 篇穿搭共提供 34 件可试单品。点单品保留当前模特和其他部位，点「试穿整套」替换上装、下装和鞋子。内搭和外套均占用上装位。访客使用本机素材，登录后点选会把对应单品加入该账号的衣柜，重复点选复用原记录。两位原模特的预览不调用生成接口。
- 两位原模特都能浏览七种分类。点右侧分类进入单品列表，再次点选已穿单品可移除。左箭头或系统返回可回到分类。
- 通过「衣柜 → 添加衣服」或「社区 → 菜单」登录。默认连接 WearFlow 服务，无需填写地址。登录后显示该账号的单品，点人物下方「切换模特」可在两位平台模特之间切换。再次点已选单品可移除，在任一分类下点「管理 → 编辑分类和适用人群」可修改单品归类。
- 连衣裙、外套、上衣、下装、袜子、鞋子、饰品这七种分类用于浏览，按名称和试穿部位初步归类。手动调整分类按账号保存在本机。服务端试穿仍使用上装、下装和鞋子三个部位，同一部位选新单品会替换旧单品。
- 在衣柜右上角点「添加衣服」，未登录时先登录，随后可拍照或从相册选图。点「上传并自动抠图」，核对识别结果，勾选要保留的单品，点「确认加入衣柜」。右侧会打开第一件适合当前模特的新衣服所在的分类。已有单品图也可以用「手动录入」。自动抠图、准备预览和生成试穿图可能产生模型费用。点「我的搭配 → 查看试穿记录」查看或下载历史结果。
- 登录状态只在当前进程保留。收藏、关注、点赞和旧版保存的搭配按访客或账号保存在本机。社区没有联网发布、个性化推荐或本人照片试穿。搜索按本地关键词匹配，语音输入需设备提供识别服务。

## 连接后端

调试版首次使用默认连接 `http://127.0.0.1:8000`，地址偏好与发布版分开保存。内测版和正式版默认连接 `https://114.132.247.164`。曾成功连接其他服务器时会保留上次地址，点「恢复默认服务器」即可切回。自定义地址点「更改」填写 HTTPS 根地址，不带 `/api/v1`。通过「登录」连接与网页相同的服务器和账号，才能看到同一衣柜。千问及邮件配置都留在服务器上。

本机调试先按[根目录说明](../README.md)启动后端，默认端口 8000，启动模拟器后在仓库根目录运行：

```sh
./android/local.sh
```

脚本通过 adb reverse 连接本机端口，构建并启动 App。调试版登录页点「恢复默认服务器」即可回到本机。模拟器重启后需再次转发。若已用 Android Studio 运行，只需执行 `adb reverse tcp:8000 tcp:8000`。连接多个设备时设置 ANDROID_SERIAL。仅允许本机回环地址使用 HTTP，以匹配后端的 Cookie 安全设置。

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

## 三人内测流程

1. 开发者从最新 dev 创建 feat 分支，在 Android Studio 自测后提交 PR，合并目标选 dev。仅改客户端无需部署后端。服务器只检出 main。
2. 安卓代码或打包流程合入 dev 后，[Android APK](https://github.com/Miles-Wong-123/WearFlow/actions/workflows/android.yml) 自动构建，检查通过后用固定内测密钥签名并发布预发布版。功能分支和 main 只做构建检查。可在 Actions 选择 dev 手动重打。测试 APK 的版本号后缀为流水号加 1000。
3. 两名测试人员在 [Releases](https://github.com/Miles-Wong-123/WearFlow/releases) 找最上面的新版内测，下载 **WearFlow.apk**。首次打开「WearFlow 内测」，用各自账号登录。旧调试版与内测版独立，服务器上的个人衣柜仍可同步，本机收藏不会跨应用转移。此后直接安装新版，无需卸载。
4. 一人重点测试社区搜索、分类切换和换装，一人重点测试登录、入库和试穿。使用真实服务会保存数据，生成图片可能产生费用。请使用各自的测试账号和非敏感样图。
5. 从社区左上角菜单查看版本，按问题分别[提交反馈](https://github.com/Miles-Wong-123/WearFlow/issues/new?template=android-feedback.yml)。仓库与附件公开，勿上传个人照片、密码、验证码或未经处理的日志。修复后在同一条 Issue 回复复测版本和结果。
6. 团队验收通过后再从 dev 提 PR 到 main。正式发行签名与内测签名分开管理。

## 签名与校验

GitHub 的 android-beta 环境仅允许 dev 分支，签名任务不检出源码。GitHub Actions 中的 unsigned-beta 是未签名中间文件，测试者只下载 Releases 的 APK。请妥善备份加密密钥库，保持别名 wearflow-beta 及同一证书。不要将密钥库、口令或其编码写入 Git。下载后可在 APK 目录执行：

```sh
shasum -a 256 -c WearFlow.apk.sha256
apksigner verify --print-certs WearFlow.apk
```

内测签名证书 SHA-256 为 `2356a55cae7d60d592b234258415c301732046975d710f33e7a5b164aa28bae0`。
