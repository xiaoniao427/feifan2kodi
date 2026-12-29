# feifan2kodi

非凡资源（ffzy.tv）Kodi 插件：分类浏览、搜索、多线路多集播放。

## 功能

- 分类浏览：电影 / 连续剧 / 综艺 / 动漫及各细分分类，带分页
- 搜索：键盘输入关键词
- 播放：自动解析分享页为 m3u8 直链，多集剧集列出选集
- 观看进度：列表标注「续 N 分钟」/「✓ 已看」，播放时从上次位置继续
- 库节点挂载：可选把电影、电视剧入口挂到 Kodi 原版视频分区（无需添加视频源）

## 安装

### 从 Release 安装（推荐）

1. 打开 <https://github.com/xiaoniao427/feifan2kodi/releases>
2. 下载最新版 `plugin.video.feifan.zip`
3. Kodi → 插件 → 从 zip 文件安装 → 选择下载的 zip
4. 或在 Kodi 文件管理器中把 zip 拷到设备后选择

### 本地安装

```bash
git clone https://github.com/xiaoniao427/feifan2kodi
cd feifan2kodi
python3 pack.py   # 生成 plugin.video.feifan.zip（含 addon.xml/default.py/service.py/settings.xml）
```

或直接：

```bash
zip -r ../plugin.video.feifan.zip addon.xml default.py service.py resources/settings.xml
```

然后在 Kodi 中「从 zip 文件安装」选择该 zip。

> zip 内必须是 `plugin.video.feifan/` 顶层目录结构，否则 Kodi 无法识别。

## 使用

进入 Kodi 插件 → 视频插件 → 非凡资源，选择分类或搜索即可。

## 设置

| 开关 | 默认 | 作用 |
| --- | --- | --- |
| 加入 Kodi 原版电影/电视剧分区 | 关 | 在 Kodi 视频分区里挂载本插件的电影、电视剧入口。**开启后需重启 Kodi** |
| 记录观看进度 | 开 | 列表里标注「续 N 分钟」/「✓ 已看」，并让播放从上次位置继续。会在后台常驻一个极轻量的服务 |

> 库节点是写进 `special://profile/library/video/` 的，首次开启时插件会先把 Kodi 自带的默认节点整棵复制过来（否则原生电影/电视剧入口会被顶掉）。关掉开关会删掉本插件的两个节点文件，重启后原生入口恢复。

## 说明

- 接口：`https://www.ffzy.tv/api.php/provide/vod/`（非凡开放接口）
- 播放链接为限时签名链接，无需缓存，直接播放
- 需要网络可访问非凡资源域名

## 免责声明

本项目仅作为技术学习用途，不存储、不复制、不传播任何视频文件，所有内容均来自非凡资源公开接口。请遵守当地法律法规，支持正版。

## License

GNU Affero General Public License v3.0
