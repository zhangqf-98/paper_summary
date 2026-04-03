const results = document.getElementById('results');
const updatedAt = document.getElementById('updatedAt');
const statusText = document.getElementById('statusText');
const modeText = document.getElementById('modeText');
const modelNameText = document.getElementById('modelNameText');
const baseUrlText = document.getElementById('baseUrlText');
const errorBanner = document.getElementById('errorBanner');
const sourceFilter = document.getElementById('sourceFilter');
const keywordInput = document.getElementById('keywordInput');
const limitFilter = document.getElementById('limitFilter');
const refreshButton = document.getElementById('refreshButton');
const paperTemplate = document.getElementById('paperTemplate');

function truncate(text, maxLength = 380) {
  if (!text) {
    return '当前没有可展示的内容。';
  }
  return text.length > maxLength ? `${text.slice(0, maxLength)}...` : text;
}

function renderContributionList(container, items) {
  container.innerHTML = '';
  const normalized = Array.isArray(items) ? items.filter(Boolean) : [];
  if (!normalized.length) {
    const li = document.createElement('li');
    li.textContent = '当前没有可靠的贡献提炼结果。';
    container.appendChild(li);
    return;
  }
  normalized.forEach((item) => {
    const li = document.createElement('li');
    li.textContent = item;
    container.appendChild(li);
  });
}

function buildQuery() {
  const params = new URLSearchParams();
  params.set('limit', limitFilter.value);
  if (sourceFilter.value) {
    params.set('source', sourceFilter.value);
  }
  if (keywordInput.value.trim()) {
    params.set('q', keywordInput.value.trim());
  }
  return params.toString();
}

function renderSources(payload) {
  results.innerHTML = '';
  const fragments = document.createDocumentFragment();
  const sourceNames = Object.keys(payload.sources || {});

  if (!sourceNames.length) {
    results.innerHTML = '<div class="empty-state">没有可展示的数据源。</div>';
    return;
  }

  sourceNames.forEach((sourceName) => {
    const papers = payload.sources[sourceName] || [];
    const section = document.createElement('section');
    section.className = 'source-section';

    const header = document.createElement('div');
    header.className = 'source-section-header';
    header.innerHTML = `<h2>${sourceName}</h2><span>${papers.length} 篇</span>`;
    section.appendChild(header);

    if (!papers.length) {
      const empty = document.createElement('div');
      empty.className = 'empty-state';
      empty.textContent = '当前筛选条件下没有结果。';
      section.appendChild(empty);
      fragments.appendChild(section);
      return;
    }

    const grid = document.createElement('div');
    grid.className = 'source-paper-grid';

    papers.forEach((paper) => {
      const node = paperTemplate.content.firstElementChild.cloneNode(true);
      const collapsible = node.querySelector('.paper-collapsible');
      const toggleButton = node.querySelector('.paper-toggle');
      node.querySelector('.source-badge').textContent = paper.source;
      node.querySelector('.paper-date').textContent = paper.published || '最新可用';
      node.querySelector('.paper-title').textContent = paper.title;
      node.querySelector('.paper-authors').textContent = paper.authors?.join(', ') || '作者信息缺失';
      node.querySelector('.paper-venue').textContent = paper.venue || paper.meta || '';
      node.querySelector('.paper-mode').textContent = `${paper.enrichment_mode === 'llm' ? '大模型解读' : '规则提取'}${paper.enrichment_note ? ` · ${paper.enrichment_note}` : ''}`;
      const metaItems = [
        `作者: ${paper.authors?.join(', ') || '作者信息缺失'}`,
        `来源: ${paper.source}`,
        `发布时间: ${paper.published || '未知'}`,
      ];
      if (paper.code_url) {
        metaItems.push(`代码: ${paper.code_url}`);
      }
      if (paper.meta) {
        metaItems.push(paper.meta);
      }
      node.querySelector('.paper-meta').textContent = metaItems.join(' | ');
      node.querySelector('.paper-reason').textContent = truncate(paper.recommendation_reason || paper.summary);
      renderContributionList(node.querySelector('.paper-contributions'), paper.contributions);
      node.querySelector('.paper-abstract-en').textContent = truncate(paper.abstract_en || paper.summary || '未获取到英文摘要。', 800);
      node.querySelector('.paper-abstract-zh').textContent = truncate(paper.abstract_zh || '未获取到中文摘要。', 800);
      node.querySelector('.paper-methodology').textContent = truncate(paper.methodology || '未获取到方法总结。', 500);
      node.querySelector('.paper-experiments').textContent = truncate(paper.experiments || '未获取到实验结果总结。', 500);

      toggleButton.addEventListener('click', () => {
        const expanded = toggleButton.getAttribute('aria-expanded') === 'true';
        toggleButton.setAttribute('aria-expanded', String(!expanded));
        toggleButton.textContent = expanded ? '展开详情' : '收起详情';
        collapsible.classList.toggle('hidden', expanded);
      });

      const paperLink = node.querySelector('.paper-link');
      paperLink.href = paper.link;

      const pdfLink = node.querySelector('.paper-pdf');
      if (paper.pdf_url) {
        pdfLink.href = paper.pdf_url;
        pdfLink.classList.remove('hidden');
      }

      const codeLink = node.querySelector('.paper-code');
      if (paper.code_url) {
        codeLink.href = paper.code_url;
        codeLink.classList.remove('hidden');
      }

      grid.appendChild(node);
    });

    section.appendChild(grid);
    fragments.appendChild(section);
  });

  results.appendChild(fragments);
}

async function loadPapers() {
  statusText.textContent = '加载中';
  refreshButton.disabled = true;
  errorBanner.classList.add('hidden');
  errorBanner.textContent = '';

  try {
    const response = await fetch(`/api/papers?${buildQuery()}`, { cache: 'no-store' });
    const payload = await response.json();

    if (!response.ok) {
      throw new Error(payload.error || '请求失败');
    }

    renderSources(payload);
    updatedAt.textContent = payload.updatedAt || '-';
    statusText.textContent = '已更新';
    modeText.textContent = payload.llmEnabled ? '大模型 + 规则回退' : '规则提取';
    modelNameText.textContent = payload.llmConfig?.model || '未配置';
    baseUrlText.textContent = payload.llmConfig?.baseUrl || '未配置';

    const errors = payload.errors || {};
    const errorEntries = Object.entries(errors);
    if (errorEntries.length) {
      errorBanner.textContent = errorEntries.map(([source, message]) => `${source}: ${message}`).join(' | ');
      errorBanner.classList.remove('hidden');
    }
  } catch (error) {
    statusText.textContent = '失败';
    results.innerHTML = `<div class="empty-state">${error.message}</div>`;
    errorBanner.textContent = error.message;
    errorBanner.classList.remove('hidden');
  } finally {
    refreshButton.disabled = false;
  }
}

refreshButton.addEventListener('click', loadPapers);
sourceFilter.addEventListener('change', loadPapers);
limitFilter.addEventListener('change', loadPapers);

let typingTimer;
keywordInput.addEventListener('input', () => {
  clearTimeout(typingTimer);
  typingTimer = setTimeout(loadPapers, 250);
});

loadPapers();