/** Markdown 渲染配置。整个应用共用一个实例。 */

// 用 /lib/common 而不是全量包：只带约 35 种常用语言，
// 全量包会把所有语言的高亮规则都打进 bundle（体积差约 4 倍）。
import hljs from 'highlight.js/lib/common'
import MarkdownIt from 'markdown-it'

// 代码高亮的主题样式。
import 'highlight.js/styles/github.css'

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function highlightCode(code: string, language: string): string {
  if (language && hljs.getLanguage(language)) {
    try {
      return hljs.highlight(code, { language, ignoreIllegals: true }).value
    } catch {
      // 高亮失败时落到纯文本分支，不影响渲染。
    }
  }
  return escapeHtml(code)
}

export const markdown = new MarkdownIt({
  // 关键：模型输出属于**不可信内容**，必须禁止原始 HTML，否则形如
  // <img onerror=...> 的回答会直接变成 XSS。
  html: false,
  linkify: true,
  breaks: true,
})

// 代码块自带语言标签和复制按钮。复制逻辑在 MessageBubble 里做事件委托，
// 这里只负责输出结构；按钮文案由前端在点击后临时改成「已复制」。
markdown.renderer.rules.fence = (tokens, idx) => {
  const token = tokens[idx]
  const info = (token.info || '').trim().split(/\s+/)[0] || ''
  const language = info && hljs.getLanguage(info) ? info : ''
  const label = info || 'text'
  const highlighted = highlightCode(token.content, language)
  const codeClass = language ? ` class="language-${escapeHtml(language)}"` : ''
  return (
    '<div class="code-block">' +
    '<div class="code-block-head">' +
    `<span class="code-lang">${escapeHtml(label)}</span>` +
    '<button class="code-copy" type="button">复制</button>' +
    '</div>' +
    `<pre class="hljs"><code${codeClass}>${highlighted}</code></pre>` +
    '</div>'
  )
}

export function renderMarkdown(source: string): string {
  return markdown.render(source ?? '')
}
