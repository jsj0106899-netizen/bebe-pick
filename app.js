/* =========================================================================
   베베픽 · 오늘의 육아 체험단 모음
   데이터: data/campaigns.js (window.CAMPAIGNS_DATA) — scripts/collect_campaigns.py가 생성
   ========================================================================= */
(function () {
  'use strict';

  /* ---------- 0. 데이터 ---------- */
  var PAYLOAD = window.CAMPAIGNS_DATA || { meta: {}, campaigns: [] };
  var META = PAYLOAD.meta || {};
  var ALL = (PAYLOAD.campaigns || []).slice();

  var PAGE_SIZE = 15;
  var AGE_GROUPS = {
    preg: ['pregnancy', 'newborn'],
    infant: ['infant'],
    toddler: ['toddler'],
    all_ages: ['all_ages'],
    elementary: ['elementary']
  };
  var SAVED_KEY = 'bebepick:saved:v1';
  var WEEKDAYS = ['일', '월', '화', '수', '목', '금', '토'];

  var state = {
    q: '',
    age: 'all',
    type: 'all',
    sort: 'deadline',
    quick: 'all',
    shown: PAGE_SIZE,
    saved: {}
  };

  var byId = {};
  ALL.forEach(function (c) { byId[c.id] = c; });

  /* ---------- 1. 유틸 ---------- */
  function $(id) { return document.getElementById(id); }

  function esc(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function hashBrand(name) {
    var h = 0;
    for (var i = 0; i < name.length; i += 1) {
      h = (h * 31 + name.charCodeAt(i)) % 360;
    }
    var hue = h;
    return '--m1:hsl(' + hue + ',46%,42%);--m2:hsl(' + ((hue + 32) % 360) + ',52%,54%)';
  }

  function monoChar(brand) {
    var text = String(brand || '베').replace(/\s+/g, '');
    return text.charAt(0) || '베';
  }

  function ddayTone(c) {
    if (c.dday === 0) return 'hot';
    if (typeof c.dday === 'number' && c.dday <= 2) return 'warm';
    return 'cool';
  }

  function timeLabel(c) {
    return c.deadline_label ? '~' + c.deadline_label : '기간 미정';
  }

  function savedCount() { return Object.keys(state.saved).length; }

  function loadSaved() {
    try {
      var raw = window.localStorage.getItem(SAVED_KEY);
      var parsed = raw ? JSON.parse(raw) : null;
      state.saved = parsed && typeof parsed === 'object' ? parsed : {};
    } catch (err) {
      state.saved = {};
    }
  }

  function persistSaved() {
    try {
      window.localStorage.setItem(SAVED_KEY, JSON.stringify(state.saved));
    } catch (err) { /* 저장할 수 없는 환경(미리보기 등)에서는 무시 */ }
  }

  /* ---------- 2. 필터 ---------- */
  function haystack(c) {
    return [c.title, c.brand, c.summary, c.type, (c.ages || []).join(' '),
      (c.keywords || []).join(' '), (c.items || []).join(' ')]
      .join(' ')
      .toLowerCase();
  }

  function matchesQuery(c, tokens) {
    if (!tokens.length) return true;
    var hay = haystack(c);
    for (var i = 0; i < tokens.length; i += 1) {
      if (hay.indexOf(tokens[i]) === -1) return false;
    }
    return true;
  }

  function getFiltered() {
    var tokens = state.q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    var ageKeys = state.age === 'all' ? null : AGE_GROUPS[state.age] || [];

    var list = ALL.filter(function (c) {
      if (!matchesQuery(c, tokens)) return false;

      if (ageKeys) {
        var hitAge = (c.age_keys || []).some(function (k) { return ageKeys.indexOf(k) !== -1; });
        if (!hitAge) return false;
      }
      if (state.type !== 'all') {
        var types = c.types && c.types.length ? c.types : [c.type];
        if (types.indexOf(state.type) === -1) return false;
      }
      if (state.quick === 'soon' && !(typeof c.dday === 'number' && c.dday <= 1)) return false;
      if (state.quick === 'new' && !c.is_new) return false;
      if (state.quick === 'saved' && !state.saved[c.id]) return false;
      return true;
    });

    list.sort(function (a, b) {
      if (state.sort === 'new') {
        return String(b.posted_kst || '').localeCompare(String(a.posted_kst || ''));
      }
      var da = typeof a.dday === 'number' ? a.dday : 999;
      var db = typeof b.dday === 'number' ? b.dday : 999;
      if (da !== db) return da - db;
      return String(a.deadline_iso || '').localeCompare(String(b.deadline_iso || ''));
    });

    return list;
  }

  /* ---------- 3. 마크업 ----------. */
  function pills(c) {
    var out = '';
    var types = c.types && c.types.length ? c.types : [c.type];
    types.forEach(function (t) { out += '<span class="pill pill--type">' + esc(t) + '</span>'; });
    (c.ages || []).forEach(function (a) { out += '<span class="pill">' + esc(a) + '</span>'; });
    (c.methods || []).forEach(function (m) { out += '<span class="pill">' + esc(m) + '</span>'; });
    return out;
  }

  function mediaHTML(c, variant) {
    var img = '';
    if (c.image) {
      var alt = variant === 'sheet' ? ' alt="' + esc(c.brand + ' ' + c.title + ' 대표 이미지') + '"' : ' alt=""';
      img = '<img class="media__img" src="' + esc(c.image) + '"' + alt +
        ' loading="' + (variant === 'sheet' ? 'eager' : 'lazy') + '" decoding="async">';
    }
    var badge = variant === 'card'
      ? '<span class="dday dday--' + ddayTone(c) + '">' + esc(c.dday_label || '기간미정') + '</span>'
      : '';
    return '' +
      '<span class="media media--' + variant + (c.image ? '' : ' is-empty') + '" style="' + hashBrand(c.brand) + '">' +
        '<span class="media__fallback" aria-hidden="true">' +
          '<span class="media__mono">' + esc(monoChar(c.brand)) + '</span>' +
          '<span class="media__note">사진 준비 중</span>' +
        '</span>' +
        img +
        badge +
      '</span>';
  }

  function cardHTML(c) {
    var isSaved = !!state.saved[c.id];
    return '' +
      '<article class="card" data-id="' + esc(c.id) + '">' +
        '<button class="card__main" type="button" data-open="' + esc(c.id) + '"' +
          ' aria-haspopup="dialog" aria-label="' + esc(c.brand + ' ' + c.title + ', ' + (c.dday_label || '')) + '">' +
          mediaHTML(c, 'card') +
          '<span class="card__body">' +
            '<span class="card__top">' +
              '<span class="mono" style="' + hashBrand(c.brand) + '" aria-hidden="true">' + esc(monoChar(c.brand)) + '</span>' +
              '<span class="brandline">' +
                '<span class="brandline__name">' + esc(c.brand) + '</span>' +
                (c.is_new ? '<span class="tag-new">NEW</span>' : '') +
              '</span>' +
            '</span>' +
            '<span class="card__title">' + esc(c.title) + '</span>' +
            '<span class="card__summary">' + esc(c.summary || '') + '</span>' +
            '<span class="card__foot">' + pills(c) + '</span>' +
          '</span>' +
        '</button>' +
        '<div class="card__stub">' +
          '<button class="save' + (isSaved ? ' is-on' : '') + '" type="button" data-save="' + esc(c.id) + '"' +
            ' aria-pressed="' + (isSaved ? 'true' : 'false') + '" aria-label="' + (isSaved ? '찜 해제' : '찜하기') + '">' +
            '<svg viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M10 16.5s-6-3.7-6-7.6A3.4 3.4 0 0 1 10 6.6a3.4 3.4 0 0 1 6 2.3c0 3.9-6 7.6-6 7.6z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/></svg>' +
            '<span>찜</span>' +
          '</button>' +
          '<span class="stub__time">' + esc(timeLabel(c)) + '</span>' +
          '<a class="stub__link" href="' + esc(c.source_url) + '" target="_blank" rel="noopener noreferrer">원문' +
            '<svg viewBox="0 0 12 12" fill="none" aria-hidden="true"><path d="M3 9l6-6M4.6 3H9v4.4" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>' +
          '</a>' +
        '</div>' +
      '</article>';
  }

  function adCardHTML() {
    return '' +
      '<aside class="adcard" aria-label="광고 영역">' +
        '<div>' +
          '<span class="adcard__label">AD</span>' +
          '<p class="adcard__title">배너 광고 영역</p>' +
          '<p class="adcard__desc">목록 중간에 자연스럽게 들어가는 광고 자리예요.<br>애드센스 승인 후 이 위치에 노출됩니다. (샘플)</p>' +
        '</div>' +
      '</aside>';
  }

  function sheetHTML(c) {
    var isSaved = !!state.saved[c.id];
    var steps = (c.steps || []).map(function (s) { return '<li>' + esc(s) + '</li>'; }).join('');
    var schedule = (c.schedule || []).map(function (s) { return '<li>' + esc(s) + '</li>'; }).join('');
    var rewards = (c.rewards || []).map(function (r) { return '<li>' + esc(r) + '</li>'; }).join('');
    var keywords = (c.keywords || []).slice(0, 4).map(function (k) {
      return '<span class="pill">#' + esc(k) + '</span>';
    }).join('');

    var out = '' +
      mediaHTML(c, 'sheet') +
      '<div class="dsheet__content">' +
      '<div class="dsheet__head">' +
        '<span class="mono" style="' + hashBrand(c.brand) + '" aria-hidden="true">' + esc(monoChar(c.brand)) + '</span>' +
        '<span class="brandline">' +
          '<span class="brandline__name">' + esc(c.brand) + '</span>' +
          (c.is_new ? '<span class="tag-new">NEW</span>' : '') +
        '</span>' +
        '<span class="dday dday--' + ddayTone(c) + '">' + esc(c.dday_label || '기간미정') + '</span>' +
      '</div>' +
      '<h2 class="dsheet__title" id="sheetTitle">' + esc(c.title) + '</h2>' +
      '<div class="dsheet__pills">' + pills(c) + '</div>' +
      (c.description ? '<p class="dsheet__desc">' + esc(c.description) + '</p>' : '');

    if (steps) {
      out += '<section class="dblock"><h3 class="dblock__title">' +
        '<svg viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M2.5 8.5l3.2 3.2 7.8-7.8" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>' +
        '신청 방법</h3><ol class="steps">' + steps + '</ol></section>';
    }

    if (schedule) {
      out += '<section class="dblock"><h3 class="dblock__title">' +
        '<svg viewBox="0 0 16 16" fill="none" aria-hidden="true"><circle cx="8" cy="8" r="6.2" stroke="currentColor" stroke-width="1.5"/><path d="M8 4.6V8l2.4 1.6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>' +
        '일정</h3><ul class="dlist">' + schedule + '</ul></section>';
    }

    if (rewards) {
      out += '<section class="dblock"><h3 class="dblock__title">' +
        '<svg viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M2.5 6.2h11v2.1h-11zM3.6 8.3v4.4h8.8V8.3M8 6.2v6.5M8 6.2S6.8 2.4 5.2 3.3C3.9 4 4.7 6.2 8 6.2zM8 6.2s1.2-3.8 2.8-2.9c1.3.7.5 2.9-2.8 2.9z" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/></svg>' +
        '혜택 · 리워드</h3><div class="rewardbox"><ul>' + rewards + '</ul></div></section>';
    }

    out += '' +
      '<section class="slot" aria-label="광고 영역">' +
        '<span class="slot__label">AD · 쿠팡 파트너스</span>' +
        '<p class="slot__title">관련 육아템 최저가 보기</p>' +
        '<p class="slot__desc">이 공고의 제품과 비슷한 육아용품을 최저가로 모아 보여 줄 자리입니다. 파트너스 승인 후 상품 링크가 들어갑니다. (샘플)</p>' +
      '</section>' +
      '<div class="cta">' +
        '<a class="btn btn--primary" href="' + esc(c.source_url) + '" target="_blank" rel="noopener noreferrer">공고 원문 보러가기' +
          '<svg viewBox="0 0 12 12" width="12" height="12" fill="none" aria-hidden="true"><path d="M3 9l6-6M4.6 3H9v4.4" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>' +
        '</a>' +
        '<div class="cta__row">' +
          '<button class="btn btn--save' + (isSaved ? ' is-on' : '') + '" type="button" data-save="' + esc(c.id) + '"' +
            ' aria-pressed="' + (isSaved ? 'true' : 'false') + '">' +
            '<svg viewBox="0 0 20 20" fill="none" aria-hidden="true"><path d="M10 16.5s-6-3.7-6-7.6A3.4 3.4 0 0 1 10 6.6a3.4 3.4 0 0 1 6 2.3c0 3.9-6 7.6-6 7.6z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/></svg>' +
            (isSaved ? '찜한 공고' : '찜해두기') +
          '</button>' +
          '<a class="btn" href="' + esc(c.source_url) + '" target="_blank" rel="noopener noreferrer">신청 페이지</a>' +
        '</div>' +
        '<p class="cta__note">신청·문의는 브랜드 원문에서 진행돼요. 마감과 조건은 원문을 확인해 주세요.</p>' +
      '</div>' +
      '<div class="meta-row">' +
        '<span>마감 ' + esc(c.deadline_label || '미정') + '</span>' +
        (c.posted_kst ? '<span>등록 ' + esc(c.posted_kst.slice(0, 10)) + '</span>' : '') +
        (c.reviewer ? '<span>' + esc(c.reviewer) + '</span>' : '') +
        (keywords ? '<span>' + keywords + '</span>' : '') +
      '</div>' +
      '<section class="slot" aria-label="광고 영역">' +
        '<span class="slot__label">AD · 애드센스</span>' +
        '<p class="slot__title">디스플레이 광고 영역</p>' +
        '<p class="slot__desc">공고를 다 본 뒤 노출되는 하단 광고 자리입니다. (샘플)</p>' +
      '</section>' +
      '</div>';

    return out;
  }

  /* ---------- 4. 렌더 ---------- */
  var el = {};

  function updateCounts() {
    var soon = 0;
    var fresh = 0;
    ALL.forEach(function (c) {
      if (typeof c.dday === 'number' && c.dday <= 1) soon += 1;
      if (c.is_new) fresh += 1;
    });
    el.cntAll.textContent = String(ALL.length);
    el.cntSoon.textContent = String(soon);
    el.cntNew.textContent = String(fresh);
    el.cntSaved.textContent = String(savedCount());
  }

  function updateQuickChips() {
    var chips = el.quick.querySelectorAll('.quick__chip');
    for (var i = 0; i < chips.length; i += 1) {
      var on = chips[i].getAttribute('data-quick') === state.quick;
      chips[i].classList.toggle('is-on', on);
      chips[i].setAttribute('aria-pressed', on ? 'true' : 'false');
    }
  }

  function render() {
    var list = getFiltered();
    var shown = list.slice(0, state.shown);

    var html = '';
    for (var i = 0; i < shown.length; i += 1) {
      html += cardHTML(shown[i]);
      if ((i === 5 || i === 17) && list.length > 8 && i < shown.length - 1) {
        html += adCardHTML();
      }
    }
    el.grid.innerHTML = html;

    var filtered = state.q || state.age !== 'all' || state.type !== 'all' || state.quick !== 'all';
    el.resultText.innerHTML = filtered
      ? '조건에 맞는 공고 <b>' + list.length + '</b>건 · 전체 ' + ALL.length + '건'
      : '오늘 신청 가능한 공고 <b>' + list.length + '</b>건';

    el.empty.hidden = list.length !== 0;
    el.grid.hidden = list.length === 0;
    el.moreBtn.hidden = list.length <= state.shown;
    el.resetBtn.hidden = !filtered;

    updateCounts();
    updateQuickChips();
  }

  /* ---------- 5. 상세 시트 ---------- */
  var lastFocused = null;

  function hideSheet() {
    if (el.sheet.hidden) return;
    el.sheet.hidden = true;
    el.sheet.setAttribute('aria-hidden', 'true');
    el.sheetBody.innerHTML = '';
    document.body.classList.remove('is-locked');
    if (lastFocused && lastFocused.focus) {
      try { lastFocused.focus(); } catch (err) { /* noop */ }
    }
    lastFocused = null;
  }

  function openSheet(id, push) {
    var c = byId[id];
    if (!c) return;

    if (push !== false) {
      if (el.sheet.hidden) {
        lastFocused = document.activeElement;
        window.history.pushState({ campaign: id }, '', '#/c/' + id);
      } else {
        window.history.replaceState({ campaign: id }, '', '#/c/' + id);
      }
    }

    el.sheetBody.innerHTML = sheetHTML(c);
    el.sheet.hidden = false;
    el.sheet.setAttribute('aria-hidden', 'false');
    document.body.classList.add('is-locked');
    el.sheetBody.scrollTop = 0;
    try { el.sheetPanel.focus({ preventScroll: true }); } catch (err) { el.sheetPanel.focus(); }
  }

  function closeSheet() {
    if (window.history.state && window.history.state.campaign) {
      window.history.back();
      return;
    }
    hideSheet();
  }

  /* 이미지 로드 실패 시 브랜드 색 대체 배지(placeholder)로 바꿉니다. */
  function handleMediaError(ev) {
    var target = ev.target;
    if (!target || target.tagName !== 'IMG' || !target.classList.contains('media__img')) return;
    var media = target.closest ? target.closest('.media') : null;
    if (media) media.classList.add('is-failed');
  }

  function toggleSave(id) {
    if (state.saved[id]) {
      delete state.saved[id];
    } else {
      state.saved[id] = Date.now();
    }
    persistSaved();
    render();
    if (!el.sheet.hidden) {
      var c = byId[id];
      if (c) {
        var keep = el.sheetBody.scrollTop;
        el.sheetBody.innerHTML = sheetHTML(c);
        el.sheetBody.scrollTop = keep;
      }
    }
  }

  /* ---------- 6. 이벤트 ---------- */
  function setAge(age) {
    state.age = age;
    state.shown = PAGE_SIZE;
    var items = el.ageFilter.querySelectorAll('.seg__item');
    for (var i = 0; i < items.length; i += 1) {
      items[i].classList.toggle('is-on', items[i].getAttribute('data-age') === age);
    }
    render();
  }

  function setType(type) {
    state.type = type;
    state.shown = PAGE_SIZE;
    var items = el.typeFilter.querySelectorAll('.seg__item');
    for (var i = 0; i < items.length; i += 1) {
      items[i].classList.toggle('is-on', items[i].getAttribute('data-type') === type);
    }
    render();
  }

  function resetFilters() {
    state.q = '';
    state.quick = 'all';
    state.shown = PAGE_SIZE;
    el.search.value = '';
    el.searchClear.hidden = true;
    setAge('all');
    setType('all');
    render();
  }

  function bind() {
    var timer = null;
    el.search.addEventListener('input', function () {
      el.searchClear.hidden = !el.search.value;
      window.clearTimeout(timer);
      timer = window.setTimeout(function () {
        state.q = el.search.value;
        state.shown = PAGE_SIZE;
        render();
      }, 130);
    });

    el.searchClear.addEventListener('click', function () {
      el.search.value = '';
      el.searchClear.hidden = true;
      state.q = '';
      state.shown = PAGE_SIZE;
      render();
      el.search.focus();
    });

    el.quick.addEventListener('click', function (ev) {
      var chip = ev.target.closest ? ev.target.closest('.quick__chip') : null;
      if (!chip) return;
      state.quick = chip.getAttribute('data-quick');
      state.shown = PAGE_SIZE;
      render();
    });

    el.ageFilter.addEventListener('click', function (ev) {
      var item = ev.target.closest ? ev.target.closest('.seg__item') : null;
      if (item) setAge(item.getAttribute('data-age'));
    });

    el.typeFilter.addEventListener('click', function (ev) {
      var item = ev.target.closest ? ev.target.closest('.seg__item') : null;
      if (item) setType(item.getAttribute('data-type'));
    });

    el.sort.addEventListener('change', function () {
      state.sort = el.sort.value;
      state.shown = PAGE_SIZE;
      render();
    });

    el.moreBtn.addEventListener('click', function () {
      state.shown += PAGE_SIZE;
      render();
    });

    el.resetBtn.addEventListener('click', resetFilters);
    el.emptyReset.addEventListener('click', resetFilters);

    el.grid.addEventListener('error', handleMediaError, true);
    el.sheetBody.addEventListener('error', handleMediaError, true);

    el.grid.addEventListener('click', function (ev) {
      var saveBtn = ev.target.closest ? ev.target.closest('[data-save]') : null;
      if (saveBtn) {
        ev.preventDefault();
        toggleSave(saveBtn.getAttribute('data-save'));
        return;
      }
      var openBtn = ev.target.closest ? ev.target.closest('[data-open]') : null;
      if (openBtn) {
        ev.preventDefault();
        openSheet(openBtn.getAttribute('data-open'), true);
      }
    });

    el.sheet.addEventListener('click', function (ev) {
      var saveBtn = ev.target.closest ? ev.target.closest('[data-save]') : null;
      if (saveBtn) {
        ev.preventDefault();
        toggleSave(saveBtn.getAttribute('data-save'));
        return;
      }
      var closer = ev.target.closest ? ev.target.closest('[data-close]') : null;
      if (closer) closeSheet();
    });

    document.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape' && !el.sheet.hidden) {
        ev.preventDefault();
        closeSheet();
        return;
      }
      if (ev.key === '/' && document.activeElement !== el.search && el.sheet.hidden) {
        ev.preventDefault();
        el.search.focus();
      }
    });

    window.addEventListener('popstate', function () {
      var st = window.history.state;
      if (st && st.campaign) {
        openSheet(st.campaign, false);
      } else {
        hideSheet();
      }
    });

    window.addEventListener('scroll', function () {
      el.appbar.classList.toggle('is-stuck', window.scrollY > 4);
    }, { passive: true });
  }

  /* ---------- 7. 시작 ---------- */
  function init() {
    el.appbar = document.querySelector('.appbar');
    el.search = $('search');
    el.searchClear = $('searchClear');
    el.quick = $('quick');
    el.ageFilter = $('ageFilter');
    el.typeFilter = $('typeFilter');
    el.sort = $('sort');
    el.grid = $('grid');
    el.empty = $('empty');
    el.resultText = $('resultText');
    el.resetBtn = $('resetBtn');
    el.emptyReset = $('emptyReset');
    el.moreBtn = $('moreBtn');
    el.sheet = $('sheet');
    el.sheetBody = $('sheetBody');
    el.sheetPanel = el.sheet.querySelector('.sheet__panel');
    el.cntAll = $('cntAll');
    el.cntSoon = $('cntSoon');
    el.cntNew = $('cntNew');
    el.cntSaved = $('cntSaved');

    var now = new Date();
    var today = (META.generated_date || '').split('-');
    var label = now.getMonth() + 1 + '월 ' + now.getDate() + '일 ' + WEEKDAYS[now.getDay()] + '요일';
    if (today.length === 3) {
      label = Number(today[1]) + '월 ' + Number(today[2]) + '일 ' + WEEKDAYS[now.getDay()] + '요일';
    }
    $('todayLabel').textContent = label;
    $('footUpdated').textContent = '업데이트 ' + (META.generated_at || '—');

    loadSaved();
    bind();
    render();

    if (window.location.hash.indexOf('#/c/') === 0) {
      var id = window.location.hash.slice(4);
      if (byId[id]) openSheet(id, false);
      else window.history.replaceState(null, '', window.location.pathname + window.location.search);
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
