# Supabase 配置（期刊页笔记与标签修改）

期刊论文列表页里的方法标签、主题标签和笔记修改存储在 Supabase。只有 BNU-CCR 组织成员登录后才能读写，访客只能看到静态网站。

## 一次性配置

1. **建项目**：登录 [supabase.com](https://supabase.com)，选择 New project，Region 选 Southeast Asia (Singapore)，套餐选 Free。数据库密码请自己保存，网站用不到它。
2. **找回调地址**：进入 Authentication → Sign In / Providers → GitHub，复制页面上显示的 Callback URL，形如 `https://<project-ref>.supabase.co/auth/v1/callback`。
3. **在 GitHub 网站上建 OAuth App**：直接打开 <https://github.com/settings/applications/new>（即 GitHub 头像 → Settings → Developer settings → OAuth Apps → New OAuth App）。不要用 Supabase 里的 Authentication → OAuth Apps，那是让 Supabase 充当登录服务的功能。
   - Application name：`Paper HOT`
   - Homepage URL：`https://bnu-ccr.github.io/Paper-Hot/`
   - Redirect URIs（旧版界面叫 Authorization callback URL）：在 Redirect URI 里粘贴第 2 步复制的地址，只填这一条；Allow wildcard matching 和 Enable Device Flow 都不勾，Expire user access tokens 保持默认勾选
   - 创建后点 Generate a new client secret，记下 Client ID 和 Client secret。
4. **启用 GitHub 登录**：回到 Supabase 的 GitHub provider 页面，打开开关，填入 Client ID 和 Client secret，保存。同一页面里把 Email provider 关掉，只保留 GitHub 登录。
5. **允许的跳转地址**：Authentication → URL Configuration。
   - Site URL：`https://bnu-ccr.github.io/Paper-Hot/`
   - Redirect URLs 添加：`https://bnu-ccr.github.io/Paper-Hot/**`、`http://localhost:3000/**`、`http://127.0.0.1:4173/**`
6. **建表和权限**：SQL Editor → New query，粘贴 [`supabase/schema.sql`](../supabase/schema.sql) 的全部内容，然后 Run。这个脚本可以重复执行。
7. **导入成员名单**：在仓库根目录运行 `supabase/members.sh`，它会生成 `.local/supabase-members.sql`（失败时不会覆盖旧文件）。把这个文件的内容粘贴到 SQL Editor 里执行，再运行 `select count(*) from public.members;` 核对人数。
8. **把公开配置写进前端**：Project Settings → API Keys，复制 Project URL 和 Publishable key（如果只有旧版，就用 `anon` key），填入 `frontend/lib/supabase-config.ts`。

Publishable / anon key 本来就是公开的，数据安全靠 `schema.sql` 里的行级权限（RLS）保证。`service_role` / secret key 不要放进前端，也不要提交到仓库。

## 成员变动

有人加入或离开组织后，重新执行第 7 步即可。脚本会用当前组织名单整体替换 `members` 表。

生成的 SQL 里有成员的 GitHub ID，而 BNU-CCR 的成员关系是不公开的，所以这个文件只放在 `.local/` 目录里，不要提交。

## 免费版暂停

免费版项目连续 7 天没有访问就会被暂停。`.github/workflows/supabase-keepalive.yml` 会在每周一、周四各访问一次数据库，防止暂停。如果项目还是被暂停了，到 Supabase 后台点 Restore 即可恢复，数据不会丢失。暂停期间，期刊页照常显示论文，只是编辑功能变成只读。
