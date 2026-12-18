# AI 搭，上爱搭

WearFlow 由 [Android 原生客户端](android/README.md) 和 FastAPI 后端组成。App 支持邮箱登录、社区试穿、个人衣柜、上传抠图和 AI 试穿。使用现有服务器时，直接用 Android Studio 打开 `android/` 即可。

## 项目结构

| 目录或文件 | 用途 |
| --- | --- |
| [android/](android/) | Kotlin 与 Jetpack Compose 客户端、构建和设备测试 |
| [backend/main.py](backend/main.py) | API 入口，提供 `/api/v1` 和 `/starter/` 预置素材 |
| [backend/api/v1/](backend/api/v1/) | 账号、模特、衣柜、上传、预览和试穿记录 |
| [backend/starter_media/](backend/starter_media/) | Android 和后端共用的模特、单品及社区试穿图层 |
| [backend/services/](backend/services/) | [提示词](backend/services/prompts.py)和[千问图像服务](backend/services/ai.py) |
| [backend/core/](backend/core/) | PostgreSQL 数据结构、数据库连接与 SeaweedFS 图片存储 |
| [backend/worker.py](backend/worker.py) | 在后台执行衣物识别、单品提取和试穿生成 |
| [scripts/](scripts/) | 本地配置、导入模特、模型测试和备份恢复 |

App 使用 `/api/v1`，例如 `GET /api/v1/garments`。写请求须带 `X-Aida-Request: 1`。接口结构见 `/openapi.json`。升级时请将旧的 `/api/health` 探活地址改为 `/api/v1/health`，根路径 `/` 和未带版本的旧接口均返回 404。

## 在 Mac 启动本地后端

需要 Docker Desktop、Docker Compose 和 Python 3。进入仓库后运行：

```sh
python3 scripts/setup.py
# 在 .env 填入 QQ_SMTP_EMAIL 和 QQ_SMTP_AUTH_CODE
docker compose up --build -d --wait
curl -fsS http://127.0.0.1:8000/api/v1/health
```

返回 `{"status":"ok"}` 后，启动安卓模拟器，在仓库根目录运行 `./android/local.sh`。调试版默认连接云端，在登录页点「更改服务器」，填写 `http://127.0.0.1:8000` 即可使用本机后端。

Compose 中的 `web` 是 API 服务，`worker` 执行后台任务。端口由 `.env` 的 `WEB_PORT` 设置。若改为 8001，请用 `adb reverse tcp:8000 tcp:8001` 更新脚本设置的端口转发，App 仍使用 8000。

## 邮箱账号与原有衣橱

在 App 内选择「注册」，填写邮箱、密码和六位验证码。用户名留空时系统自动分配。验证码 10 分钟内有效。登录后，App 在内存中保存会话 Cookie，有效期最长 7 天。退出登录会撤销当前会话，重置密码后所有设备都要重新登录。数据库使用 Argon2id 保存密码哈希。

`python3 scripts/setup.py` 为新安装和已有配置补齐 `JWT_SECRET`。每个部署在自己的 `.env` 中配置发信邮箱与授权码。服务器还需在 `APP_ORIGIN` 填入完整的公网 HTTPS 来源（如 `https://example.com`），并在反向代理中保留 Host。更新后重新创建 `web` 容器使配置生效。

升级前的个人衣物、原图和试穿记录保留在数据库与图片存储中。确认旧衣橱的主人已注册后，由管理员在原来的单人部署中执行以下命令，一次性把尚未归属的记录交给该账号。个人衣物按账号保存，初始单品和默认模特照片由应用提供。

```sh
docker compose exec web python -m backend.core.db assign-legacy-wardrobe '原主人的注册邮箱'
```

## 千问与模特照片

在本地 `.env` 设置北京地域的 `DASHSCOPE_API_KEY`，保存后运行 `docker compose up -d --force-recreate web worker`。服务端通过原生 DashScope 协议发送参考图。配置样例使用北京的 `cn-beijing.maas.qianwenaiapi.com` 端点。`DASHSCOPE_ENDPOINT` 可换成控制台列出的对应地域 DashScope 原生地址。`DASHSCOPE_TRYON_MODE` 默认使用可查询任务编号的异步接口，可按账号能力改为 `sync`。默认图片模型为 `qwen-image-3.0`。该系列每次支持一至三张参考图，整套试穿使用模特原图和按位置整理的单品图。实际效果取决于照片和模型。模型版本、北京端点和参考图格式见[阿里云接口说明](https://www.alibabacloud.com/help/en/model-studio/qwen-image-generation-and-editing-api-reference)。

如需替换默认模特，把选好的全身照放入本地 `.runtime/models/`。更换拍摄姿势后，初始单品与个人单品会为新姿势重新生成预览。当前使用青年男性 `young-man.jpg` 和青年女性 `young-woman.jpg`。也可以用千问生成候选照片，再检查站姿、面容和完整度，选定后导入：

```sh
mkdir -p .runtime/models
docker compose run --rm --user "$(id -u):$(id -g)" -v "$PWD/.runtime/models:/photos" web python -m scripts.models generate /photos
docker compose run --rm -v "$PWD/.runtime/models:/photos" web python -m scripts.models import /photos
```

生成会按缺少的文件调用模型并产生费用。有现成照片可直接执行导入。生成或导入命令末尾加 `--only young-woman` 可先用一张照片走通流程。点击试穿后，相同模特参考照和完整单品组合会复用历史结果或正在进行的任务。

## Git Flow 与服务器

生产分支为 `main`，开发集成分支为 `dev`。每项功能从最新 `dev` 建立 `feat/<功能名>`，推送功能分支后以 `dev` 为合并目标。发布时把测试通过的 `dev` 合入 `main`。服务器仅检出并更新 `main`。Compose 默认只把 API 端口绑定到主机回环地址，服务器通过具有私人访问控制的 HTTPS 反向代理提供访问。

## 迁移衣橱

在源机仓库运行 `python3 scripts/snapshot.py backup backups/wardrobe-01`。备份过程暂停 API 服务，等待任务结束，再导出数据库和含校验值的图片包。命令完成后恢复本地服务。迁移期间保留源端持久卷，并避免两端同时接受新的上传。

把备份目录复制到目标机，在新的私有 Compose 项目中配置环境并执行：

```sh
python3 scripts/setup.py
docker compose build
docker compose up -d --wait db storage
python3 scripts/snapshot.py restore backups/wardrobe-01
```

恢复要求目标数据库和存储桶为空。验收时打开一件旧单品、下载一次历史试穿、生成一套新搭配，再切换入口。切换前失败可继续使用源机；目标机已有新增资料时先保留增量备份再回切。
