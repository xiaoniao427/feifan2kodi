# feifan2kodi

非凡资源（ffzy.tv）Kodi 插件：分类浏览、搜索、多线路多集播放。

## 功能

- 分类浏览：电影 / 连续剧 / 综艺 / 动漫及各细分分类，带分页
- 搜索：键盘输入关键词
- 播放：自动解析分享页为 m3u8 直链，多集剧集列出选集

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
zip -r ../plugin.video.feifan.zip addon.xml default.py
```

然后在 Kodi 中「从 zip 文件安装」选择该 zip。

> zip 内必须是 `plugin.video.feifan/` 顶层目录结构，否则 Kodi 无法识别。

## 使用

进入 Kodi 插件 → 视频插件 → 非凡资源，选择分类或搜索即可。

## 说明

- 接口：`https://www.ffzy.tv/api.php/provide/vod/`（非凡开放接口）
- 播放链接为限时签名链接，无需缓存，直接播放
- 需要网络可访问非凡资源域名

## 免责声明

本项目仅作为技术学习用途，不存储、不复制、不传播任何视频文件，所有内容均来自非凡资源公开接口。请遵守当地法律法规，支持正版。

## License

MIT
