const statusText = document.getElementById('statusText');
const sourceCountText = document.getElementById('sourceCountText');
const llmStatusText = document.getElementById('llmStatusText');
const updatedAt = document.getElementById('updatedAt');
const currentConfigText = document.getElementById('currentConfigText');
const messageBanner = document.getElementById('messageBanner');
const results = document.getElementById('results');
const paperTemplate = document.getElementById('paperTemplate');
const fetchButton = document.getElementById('fetchButton');
const exportButton = document.getElementById('exportButton');
const exportWordButton = document.getElementById('exportWordButton');

const maxResultsInput = document.getElementById('maxResultsInput');
const themePresetInput = document.getElementById('themePresetInput');
const dateFromInput = document.getElementById('dateFromInput');
const pubmedPresetInput = document.getElementById('pubmedPresetInput');
const pubmedQueryInput = document.getElementById('pubmedQueryInput');
const exportPathInput = document.getElementById('exportPathInput');
const llmEnabledInput = document.getElementById('llmEnabledInput');
const apiKeyInput = document.getElementById('apiKeyInput');
const baseUrlInput = document.getElementById('baseUrlInput');
const modelInput = document.getElementById('modelInput');

function showMessage(message, type = 'info') {
  messageBanner.textContent = message;
  messageBanner.classList.remove('hidden', 'error', 'success');
  messageBanner.classList.add(type);
}

function clearMessage() {
  messageBanner.textContent = '';
  messageBanner.classList.add('hidden');
  messageBanner.classList.remove('error', 'success');
}

function truncate(text, maxLength = 900) {
  if (!text) {
    return '暂无内容';
  }
  return text.length > maxLength ? `${text.slice(0, maxLength)}...` : text;
}

function splitBulletItems(text) {
  const normalized = String(text || '').replaceAll('；', ';').replaceAll('。', '. ');
  const lines = normalized.split(/\n+/).map((item) => item.trim()).filter(Boolean);
  const items = [];
  lines.forEach((line) => {
    line.split(';').map((item) => item.trim()).filter(Boolean).forEach((item) => items.push(item));
  });
  return items.length ? items : [String(text || 'N/A').trim() || 'N/A'];
}

function renderBulletList(container, text, maxLength = 220) {
  container.innerHTML = '';
  splitBulletItems(text).forEach((item) => {
    const li = document.createElement('li');
    li.textContent = truncate(item, maxLength);
    container.appendChild(li);
  });
}

function buildBulletHtml(text) {
  const items = splitBulletItems(text);
  return `<ul>${items.map((item) => `<li>${escapeHtml(item)}</li>`).join('')}</ul>`;
}

function escapeHtml(text) {
  return String(text || '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function buildBaseFileName(fileName, fallbackBase = 'paperscope_latest_papers') {
  const raw = String(fileName || '').trim() || `${fallbackBase}.md`;
  return raw.replace(/\.[^.]+$/, '') || fallbackBase;
}

function triggerDownload(content, mimeType, fileName) {
  const blob = new Blob([content], { type: mimeType });
  const downloadUrl = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = downloadUrl;
  link.download = fileName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(downloadUrl);
}

function buildRichHtmlDocument(topPapers, payload) {
  const cards = topPapers.map((paper, index) => `
    <section class="export-card">
      <div class="export-rank">Top ${index + 1} · ${escapeHtml(paper.source || '')} · Score ${Number(paper.score || 0).toFixed(2)}</div>
      <h2>${escapeHtml(paper.title || '未获取标题')}</h2>
      <p class="title-cn">${escapeHtml(paper.title_cn || '未启用大模型翻译')}</p>
      <table class="meta-table">
        <tr><th>日期</th><td>${escapeHtml(paper.date || '未知')}</td><th>期刊/会议</th><td>${escapeHtml(paper.venue || '未知')}</td></tr>
        <tr><th>优秀标记</th><td>${escapeHtml(paper.excellence_tag || '无')}</td><th>影响因子</th><td>${escapeHtml(paper.impact_factor ?? 'N/A')}</td></tr>
        <tr><th>DOI</th><td colspan="3">${escapeHtml(paper.doi || 'N/A')}</td></tr>
        <tr><th>作者</th><td colspan="3">${escapeHtml((paper.authors || []).join(', ') || '未知')}</td></tr>
        <tr><th>链接</th><td colspan="3">${escapeHtml(paper.url || 'N/A')}</td></tr>
      </table>
      <h3>摘要（英文）</h3>
      <p>${escapeHtml(paper.abstract || 'N/A')}</p>
      <h3>摘要（中文）</h3>
      <p>${escapeHtml(paper.abstract_cn || 'N/A')}</p>
      <h3>点评</h3>
      <p>${escapeHtml(paper.summary || 'N/A')}</p>
      <h3>方法</h3>
      <p>${escapeHtml(paper.methodology || 'N/A')}</p>
      <h3>核心思路</h3>
      <p>${escapeHtml(paper.methodology_core || 'N/A')}</p>
      <h3>模型结构</h3>
      <p>${escapeHtml(paper.methodology_architecture || 'N/A')}</p>
      <h3>训练与推理流程</h3>
      <p>${escapeHtml(paper.methodology_process || 'N/A')}</p>
      <h3>实验结果</h3>
      <p>${escapeHtml(paper.experiments || 'N/A')}</p>
      <h3>数据集与任务</h3>
      <p>${escapeHtml(paper.experiments_datasets || 'N/A')}</p>
      <h3>指标与基线</h3>
      <p>${escapeHtml(paper.experiments_metrics || 'N/A')}</p>
      <h3>主要结论</h3>
      ${buildBulletHtml(paper.experiments_findings || 'N/A')}
      <h3>局限性</h3>
      ${buildBulletHtml(paper.experiments_limitations || 'N/A')}
    </section>
  `).join('');

  return `<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>PaperScope 论文雷达</title>
  <style>
    body { font-family: "Source Han Sans CN", "Microsoft YaHei", sans-serif; color: #1f2933; margin: 32px; }
    h1 { font-size: 28px; margin-bottom: 8px; }
    .sub { color: #667085; margin-bottom: 24px; }
    .export-card { border: 1px solid #d0d5dd; border-radius: 16px; padding: 20px; margin-bottom: 20px; page-break-inside: avoid; }
    .export-rank { color: #0f766e; font-weight: 700; margin-bottom: 10px; }
    .title-cn { color: #b45309; margin-top: 8px; }
    .meta-table { width: 100%; border-collapse: collapse; margin: 16px 0; }
    .meta-table th, .meta-table td { border: 1px solid #e4e7ec; padding: 8px 10px; vertical-align: top; text-align: left; }
    .meta-table th { width: 120px; background: #f8fafc; }
    h2 { font-size: 22px; margin: 0; }
    h3 { font-size: 16px; margin: 18px 0 8px; color: #134e4a; }
    p { line-height: 1.75; white-space: pre-wrap; margin: 0; }
    @media print {
      body { margin: 18mm; }
      .export-card { break-inside: avoid; }
    }
  </style>
</head>
<body>
  <h1>PaperScope 论文雷达</h1>
  <div class="sub">生成时间：${escapeHtml(new Date().toLocaleString('zh-CN', { hour12: false }))} | 数据源：${escapeHtml((payload.sources || []).join(', '))} | 主题：${escapeHtml(payload.theme || '未设置')} | 大模型：${payload.llmEnabled ? '开启' : '关闭'}</div>
  ${cards}
</body>
</html>`;
}

function getSelectedSources() {
  return [...document.querySelectorAll('input[name="source"]:checked')].map((node) => node.value);
}

function buildPayload() {
  const presetTheme = themePresetInput.value.trim();
  const pubmedPreset = pubmedPresetInput.value.trim();
  const pubmedQuery = pubmedQueryInput.value.trim();
  return {
    sources: getSelectedSources(),
    theme: presetTheme,
    pubmedQuery: [pubmedPreset, pubmedQuery].filter(Boolean).join(','),
    maxResults: Number(maxResultsInput.value || 8),
    dateFrom: dateFromInput.value,
    exportPath: exportPathInput.value.trim(),
    llmEnabled: llmEnabledInput.checked,
    apiKey: apiKeyInput.value.trim(),
    llmBaseUrl: baseUrlInput.value.trim(),
    llmModel: modelInput.value.trim(),
  };
}

function syncHeader(payload) {
  sourceCountText.textContent = String(payload.sources.length);
  llmStatusText.textContent = payload.llmEnabled ? '开启' : '关闭';
  currentConfigText.textContent = `sources=${payload.sources.join(',')} | theme=${payload.theme || '未设置'} | pubmedQuery=${payload.pubmedQuery || '默认'} | max=${payload.maxResults} | dateFrom=${payload.dateFrom || '未设置'} | llm=${payload.llmEnabled ? 'on' : 'off'}`;
}

function renderPapers(topPapers, sourceResults) {
  results.innerHTML = '';

  const failedSources = sourceResults.filter((item) => item.error);
  if (failedSources.length) {
    showMessage(failedSources.map((item) => `${item.source}: ${item.error}`).join(' | '), 'error');
  } else {
    clearMessage();
  }

  if (!Array.isArray(topPapers) || !topPapers.length) {
    const payload = buildPayload();
    const tip = payload.theme
      ? `当前主题“${payload.theme}”未匹配到可评分论文，请尝试放宽主题词或调整日期范围。`
      : '当前条件下没有可展示的 Top5 结果。';
    results.innerHTML = `<div class="empty-state">${tip}</div>`;
    return;
  }

  const fragment = document.createDocumentFragment();
  topPapers.forEach((paper, index) => {
    const node = paperTemplate.content.firstElementChild.cloneNode(true);
    const collapsible = node.querySelector('.paper-collapsible');
    const toggleButton = node.querySelector('.paper-toggle');
    const excellenceTag = String(paper.excellence_tag || '').trim();
    const excellenceBadge = node.querySelector('.excellence-badge');
    node.querySelector('.source-badge').textContent = `Top ${index + 1} · ${paper.source}`;
    node.querySelector('.paper-score').textContent = `Score ${paper.score.toFixed(2)}`;
    node.querySelector('.paper-title').textContent = paper.title || '未获取标题';
    node.querySelector('.paper-title-cn').textContent = paper.title_cn || '未启用大模型翻译';
    node.querySelector('.paper-date').textContent = `日期：${paper.date || '未知'}`;
    node.querySelector('.paper-venue').textContent = `期刊/会议：${paper.venue || '未知'}`;
    node.querySelector('.paper-excellence').textContent = `优秀论文标记：${excellenceTag || '无'}`;
    if (excellenceTag) {
      node.classList.add('excellent-card');
      excellenceBadge.textContent = `优秀论文 · ${excellenceTag}`;
      excellenceBadge.classList.remove('hidden');
    }
    node.querySelector('.paper-impact').textContent = `影响因子：${paper.impact_factor ?? 'N/A'}`;
    node.querySelector('.paper-doi').textContent = `DOI：${paper.doi || 'N/A'}`;
    node.querySelector('.paper-authors').textContent = `作者：${(paper.authors || []).join(', ') || '未知'}`;
    const previewAbstract = paper.abstract || paper.summary || 'No abstract preview available.';
    node.querySelector('.paper-abstract').textContent = truncate(previewAbstract, 320);
    node.querySelector('.paper-abstract-cn').textContent = truncate(paper.abstract_cn);
    node.querySelector('.paper-summary').textContent = truncate(paper.summary, 680);
    node.querySelector('.paper-methodology').textContent = truncate(paper.methodology, 1200);
    node.querySelector('.paper-methodology-core').textContent = truncate(paper.methodology_core, 700);
    node.querySelector('.paper-methodology-architecture').textContent = truncate(paper.methodology_architecture, 700);
    node.querySelector('.paper-methodology-process').textContent = truncate(paper.methodology_process, 700);
    node.querySelector('.paper-experiments').textContent = truncate(paper.experiments, 1200);
    node.querySelector('.paper-experiments-datasets').textContent = truncate(paper.experiments_datasets, 700);
    node.querySelector('.paper-experiments-metrics').textContent = truncate(paper.experiments_metrics, 700);
    renderBulletList(node.querySelector('.paper-experiments-findings'), paper.experiments_findings, 280);
    renderBulletList(node.querySelector('.paper-experiments-limitations'), paper.experiments_limitations, 280);
    node.querySelector('.paper-link').href = paper.url || '#';
    toggleButton.addEventListener('click', () => {
      const expanded = toggleButton.getAttribute('aria-expanded') === 'true';
      toggleButton.setAttribute('aria-expanded', String(!expanded));
      toggleButton.textContent = expanded ? '展开详情' : '收起详情';
      collapsible.classList.toggle('hidden', expanded);
    });
    fragment.appendChild(node);
  });
  results.appendChild(fragment);
}

async function postJson(url, payload) {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const data = await response.json();
  if (!response.ok || !data.ok) {
    throw new Error(data.error || '请求失败');
  }
  return data;
}

async function fetchPapers() {
  const payload = buildPayload();
  syncHeader(payload);
  statusText.textContent = '抓取中';
  fetchButton.disabled = true;
  exportButton.disabled = true;
  exportWordButton.disabled = true;
  try {
    const data = await postJson('/api/papers', payload);
    renderPapers(data.topPapers, data.sourceResults || []);
    updatedAt.textContent = new Date().toLocaleString('zh-CN', { hour12: false });
    statusText.textContent = '已完成';
  } catch (error) {
    results.innerHTML = `<div class="empty-state">${error.message}</div>`;
    showMessage(error.message, 'error');
    statusText.textContent = '失败';
  } finally {
    fetchButton.disabled = false;
    exportButton.disabled = false;
    exportWordButton.disabled = false;
  }
}

async function requestExportBundle() {
  const payload = buildPayload();
  syncHeader(payload);
  statusText.textContent = '导出中';
  fetchButton.disabled = true;
  exportButton.disabled = true;
  exportWordButton.disabled = true;
  const data = await postJson('/api/export', payload);
  updatedAt.textContent = new Date().toLocaleString('zh-CN', { hour12: false });
  return { payload, data };
}

function finishExportUi() {
  fetchButton.disabled = false;
  exportButton.disabled = false;
  exportWordButton.disabled = false;
}

async function exportMarkdown() {
  try {
    const { data } = await requestExportBundle();
    triggerDownload(data.markdown, 'text/markdown;charset=utf-8', data.fileName || 'paperscope_latest_papers.md');
    statusText.textContent = '已导出';
    showMessage(`Markdown 已下载到本地，文件名为 ${data.fileName || 'paperscope_latest_papers.md'}`, 'success');
  } catch (error) {
    statusText.textContent = '失败';
    showMessage(error.message, 'error');
  } finally {
    finishExportUi();
  }
}

async function exportWord() {
  try {
    const { payload, data } = await requestExportBundle();
    const html = buildRichHtmlDocument(data.topPapers || [], payload);
    const baseName = buildBaseFileName(data.fileName, 'paperscope_latest_papers');
    triggerDownload(html, 'application/msword;charset=utf-8', `${baseName}.doc`);
    statusText.textContent = '已导出';
    showMessage(`Word 已下载到本地，文件名为 ${baseName}.doc`, 'success');
  } catch (error) {
    statusText.textContent = '失败';
    showMessage(error.message, 'error');
  } finally {
    finishExportUi();
  }
}

async function loadDefaults() {
  const response = await fetch('/api/defaults', { cache: 'no-store' });
  const defaults = await response.json();
  document.title = defaults.toolName || 'PaperScope 论文雷达';
  themePresetInput.innerHTML = '<option value="">不限制</option>';
  (defaults.themePresets || []).forEach((preset) => {
    const option = document.createElement('option');
    option.value = preset;
    option.textContent = preset;
    themePresetInput.appendChild(option);
  });
  pubmedPresetInput.innerHTML = '<option value="">默认医学 AI 检索</option>';
  (defaults.pubmedQueryPresets || []).forEach((preset) => {
    const option = document.createElement('option');
    option.value = preset;
    option.textContent = preset;
    pubmedPresetInput.appendChild(option);
  });
  pubmedQueryInput.value = defaults.pubmedQuery || '';
  exportPathInput.value = defaults.exportPath || './outputs/paperscope_latest_papers.md';
  baseUrlInput.value = defaults.llmBaseUrl || 'https://api.openai.com/v1';
  modelInput.value = defaults.llmModel || 'gpt-4o-mini';
  maxResultsInput.value = defaults.maxResults || 8;
  syncHeader(buildPayload());
}

fetchButton.addEventListener('click', fetchPapers);
exportButton.addEventListener('click', exportMarkdown);
exportWordButton.addEventListener('click', exportWord);
document.querySelectorAll('input[name="source"]').forEach((node) => {
  node.addEventListener('change', () => syncHeader(buildPayload()));
});
themePresetInput.addEventListener('change', () => syncHeader(buildPayload()));
pubmedPresetInput.addEventListener('change', () => syncHeader(buildPayload()));
pubmedQueryInput.addEventListener('input', () => syncHeader(buildPayload()));
llmEnabledInput.addEventListener('change', () => syncHeader(buildPayload()));
exportPathInput.addEventListener('input', () => syncHeader(buildPayload()));
maxResultsInput.addEventListener('input', () => syncHeader(buildPayload()));
dateFromInput.addEventListener('change', () => syncHeader(buildPayload()));

loadDefaults().then(fetchPapers).catch((error) => {
  showMessage(error.message, 'error');
});