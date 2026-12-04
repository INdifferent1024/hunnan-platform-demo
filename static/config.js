/**
 * 前端连接后端配置
 * ------------------------------------------------------------------
 * 默认留空：前端页面与 FastAPI 由同一个服务托管，走同源 /api/v1。
 *
 * 如果把 static/ 单独部署到 Cloudflare Pages，把这里改成后端服务的
 * 根地址（不要带 /api/v1），例如：
 *   window.HUNNAN_API_BASE = 'https://your-backend.example.com';
 *
 * 也可以不改文件，在浏览器控制台执行：
 *   localStorage.setItem('qn_api_base', 'https://your-backend.example.com');
 */
window.HUNNAN_API_BASE = 'https://hunnan-platform-demo.app.workbuddy.host';

/* 后端若由 WorkBuddy 临时链接托管，需要带分享码才能通过网关 */
window.HUNNAN_SHARECODE = 'J4KRT5GQJR';
