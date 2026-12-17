# AI 搭，上爱搭

安卓客户端见 [Android Studio 项目](android/README.md)，使用原有账号、衣库、抠图和试穿服务。

安卓社区支持单品与整套试穿。10 篇帖子、34 件单品共用两位原模特。登录后通过 `POST /api/v1/garments/community` 将所选单品加入当前账号的衣柜，网页也能看到。目录和透明图层位于 `backend/starter_media/community-v1/`，Android 与后端共用同一份文件。

电脑端个人衣橱与 AI 试穿。右侧导入衣物并确认单品，左侧选择固定模特，点击生成后在中间查看效果。

保存单品后会为上传时选中的模特准备快速预览图层。首次给另一位模特选这件衣服时再准备一份。已准备的单品可以直接点选、替换、移除；腰线与遮挡需要更自然时，点「生成试穿」获取精细图。

## 从哪里看代码

| 目录或文件 | 用途 |
| --- | --- |
| [frontend/src/](frontend/src/) | 网页和交互，从 App.tsx 进入 |
| [backend/main.py](backend/main.py) | 后端启动入口，挂载接口与网页 |
| [backend/api/v1/](backend/api/v1/) | 网页调用的接口。uploads.py 负责上传与确认，garments.py 负责衣橱，tryons.py 负责试穿与历史 |
| [backend/services/](backend/services/) | [提示词](backend/services/prompts.py)和[千问图像服务](backend/services/ai.py) |
| [backend/core/](backend/core/) | PostgreSQL 数据结构、数据库连接与 SeaweedFS 图片存储 |
| [backend/worker.py](backend/worker.py) | 在后台执行衣物识别、单品提取和试穿生成 |
| [scripts/](scripts/) | 本地配置、导入模特、模型测试和备份恢复 |

新客户端使用 `/api/v1`，例如 `GET /api/v1/garments`。已有的 `/api` 路径使用相同的账号权限。写请求须带 `X-Aida-Request: 1`。

## 在 Mac 启动

需要 Docker Desktop、Docker Compose 和 Python 3。进入仓库后运行：

```sh
python3 scripts/setup.py
# 在 .env 填入 QQ_SMTP_EMAIL 和 QQ_SMTP_AUTH_CODE
docker compose up --build -d
```

打开 [本地网页](http://localhost:8000)。修改 `.env` 中的 `WEB_PORT` 可以避开端口冲突。新老账号的衣橱均包含两件上衣、两条长裤和两双休闲鞋。两位默认模特使用同一暖灰背景，初始单品的十二张预览图层随应用提供，点选即可换装。用「上传衣物」的手动模式导入清晰单品图、选择类别并保存，即可先使用衣橱。自动识别、提取单品图和试穿需要配置千问。

## 邮箱账号与原有衣橱

在登录按钮下方选择「立即注册」，填写邮箱、密码和 QQ SMTP 发出的六位验证码。用户名可自取，留空时系统分配「用户1」「用户2」这样的编号，并在衣橱中显示。验证码 10 分钟内有效。注册后使用邮箱和密码登录。忘记密码时，选择「通过邮箱重置密码」，输入注册邮箱收到的验证码并设置新密码。重置成功后，所有设备需要重新登录。登录会签发有效期 7 天的 JWT，浏览器通过 HttpOnly Cookie 携带，退出登录会立即撤销该次会话。数据库使用 Argon2id 加盐保存密码哈希。

`python3 scripts/setup.py` 为新安装和已有配置补齐 `JWT_SECRET`。每个部署在自己的 `.env` 中配置发信邮箱与授权码。服务器还需在 `APP_ORIGIN` 填入完整的公网 HTTPS 来源（如 `https://example.com`），并在反向代理中保留 Host。更新后重新创建 web 容器使配置生效。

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

生产分支为 `main`，开发集成分支为 `dev`。每项功能从最新 `dev` 建立 `feat/<功能名>`，推送功能分支后以 `dev` 为合并目标。发布时把测试通过的 `dev` 合入 `main`。服务器仅检出并更新 `main`。Compose 默认只把网页绑定到主机回环地址，服务器通过具有私人访问控制的 HTTPS 反向代理提供访问。

## 迁移衣橱

在源机仓库运行 `python3 scripts/snapshot.py backup backups/wardrobe-01`。备份过程暂停网页写入，等待任务结束，再导出数据库和含校验值的图片包。命令完成后恢复本地服务。迁移期间保留源端持久卷，并避免两端同时接受新的上传。

把备份目录复制到目标机，在新的私有 Compose 项目中配置环境并执行：

```sh
python3 scripts/setup.py
docker compose build
docker compose up -d --wait db storage
python3 scripts/snapshot.py restore backups/wardrobe-01
```

恢复要求目标数据库和存储桶为空。验收时打开一件旧单品、下载一次历史试穿、生成一套新搭配，再切换入口。切换前失败可继续使用源机；目标机已有新增资料时先保留增量备份再回切。
