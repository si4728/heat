(() => {
  'use strict';
  const root = document.getElementById('text-sql');
  if (!root) return;
  // Fold navigation on small screens without changing the saved preference.
  const shell = document.querySelector('.app-shell'), navToggle = document.querySelector('.sidebar-toggle');
  const smallScreen = window.matchMedia('(max-width:760px)');
  let autoCollapsed = false;
  function fitNavigation() {
    if (!shell || !navToggle) return;
    if (smallScreen.matches && !shell.classList.contains('sidebar-collapsed')) autoCollapsed = true;
    else if (smallScreen.matches || !autoCollapsed) return;
    const collapsed = smallScreen.matches;
    shell.classList.toggle('sidebar-collapsed', collapsed);
    navToggle.setAttribute('aria-expanded', String(!collapsed));
    navToggle.title = collapsed ? '왼쪽 메뉴 펼치기' : '왼쪽 메뉴 접기';
    navToggle.querySelector('[aria-hidden]').textContent = collapsed ? '›' : '‹';
    navToggle.querySelector('.sr-only').textContent = navToggle.title;
    if (!collapsed) autoCollapsed = false;
  }
  fitNavigation(); smallScreen.addEventListener('change', fitNavigation);
  if (navToggle) navToggle.addEventListener('click', () => { autoCollapsed = false; });
  const el = id => document.getElementById(`sql-${id}`);
  let token = null, busy = false, inspectionRequest = 0, exportKey = null;
  let summaryToken = null, resultVersion = 0;
  const labels = {
    occurred_at:'발생 시각 (한국시간)', username:'사용자 ID', event_type:'이벤트',
    result:'결과', reason:'사유', endpoint:'화면·API', status_code:'HTTP 상태', event_count:'건수',
    menu:'메뉴', hour:'시간대 (한국시간)', account_role:'역할', account_status:'계정 상태',
    view_screens:'조회 가능 화면', edit_screens:'수정 가능 화면',
    tube_no:'튜브번호', bundle_code:'번들', heat_exchanger_id:'열교환기 ID', unit_code:'공정', equipment_tag:'설비 Tag',
    equipment_code:'열교환기 코드', equipment_name:'설비명', inspection_count:'IRIS 검사 횟수',
    latest_inspection_date:'최근 검사일', exchanger_count:'열교환기 수 (대)',
    fluid_name:'유체명', side_code:'유체 측', equipment_list:'열교환기 목록',
    remaining_display:'예상 잔여수명', recommendation_date:'차기 검사 권고일', life_source:'산정 근거', calculation_date:'계산 기준일',
    team_code:'생산팀', exchanger_code:'설비', matching_tube_count:'조건 해당 튜브 수',
    first_display:'최초 Plugging 기준 도달', measured_estimated_loss:'측정 / 추정 최대 감육률 (%)',
    uncalculable_reason:'산정 불가 사유',
    previous_inspection_date:'직전 유효 검사일',previous_maximum_loss:'직전 최대 감육률 (%)',
    latest_maximum_loss:'최근 최대 감육률 (%)',wall_loss_increase_percent_points:'감육률 증가 (%p)',
    previous_sample_count:'직전 검사 표본',latest_sample_count:'최근 검사 표본',
    maximum_corrosion_rate_mm_per_year:'최대 적용 감육속도 (mm/년)',sample_count:'유효 검사 표본',
    total_tube_count:'전체 튜브 수량',sample_review_reason:'검사 범위 검토 근거',tube_material:'현재 Tube 재질',
    iris_applicability:'IRIS 적용 구분',inspection_cutoff_date:'조회 기간 시작일',missing_inspection_reason:'검사 이력 확인 근거',
    earliest_remaining_life_years:'가장 빠른 도달 잔여기간 (년)',earliest_limit_year:'가장 빠른 도달 연도',
    earliest_exchanger:'해당 설비',report_number:'검사 보고서',inspection_scope:'검사 구간',
    inspected_tube_count:'유효 검사 튜브 수',reported_plugging_before:'보고서 검사 전 Plugging (본)',
    reported_plugging_after:'보고서 검사 후 Plugging (본)',cumulative_actual_plugging_count:'실제 누적 완료 (본)',history_basis:'이력 해석 기준',
    year:'연도', inspection_year:'검사 연도', inspection_date:'검사일', report_date:'보고일',
    inspected_tubes:'검사 Tube 수', valid_loss_tubes:'유효 감육률 Tube 수',
    minimum_mm:'최소두께 (mm)', maximum_loss:'최대 감육률 (%)', average_loss:'평균 감육률 (%)', mean_loss:'평균 감육률 (%)',
    tube_id:'Tube ID', source_tube_id:'Tube 번호', minimum_wall_thickness_mm:'최소두께 (mm)',
    wall_loss_percent:'감육률 (%)', location_mm:'측정 위치 (mm)', iris_tube_result_id:'측정 결과 ID',
    source_page:'원문 페이지', iris_inspection_id:'검사 ID'
  };
  const charts = window.TextSqlCharts?.mount(el('chart-panel'), labels);
  function error(message) {
    el('error').textContent = message || '';
    el('error').hidden = !message;
    if (message) el('error').focus();
  }
  function reset() {
    exportKey = null; el('export').disabled = true;
    el('interpretation').hidden = true; el('interpretation').textContent = '';
    resultVersion++; summaryToken = null;
    el('commentary-panel').hidden = true; el('commentary-text').textContent = ''; el('commentary-model').textContent = '';
    el('help-title').textContent = 'Text-to-SQL 예시 질문';
    el('help-panel').hidden = true; el('help-examples').replaceChildren(); el('help-guidance').textContent = '';
    charts?.clear();
    token = null; el('code').value = ''; el('parameters').textContent = '—';
    el('copy').disabled = true; el('execute').disabled = true;
    el('result-table').hidden = true;
    el('result-table').querySelector('thead').replaceChildren();
    el('result-table').querySelector('tbody').replaceChildren();
    el('empty').hidden = false; el('empty').textContent = 'SQL을 생성하고 실행하면 결과를 확인할 수 있습니다.';
    el('result-count').textContent = '미실행';
    el('scope-details').hidden = true; el('scope-details').open = false; el('scope-list').textContent = '';
    el('result-scope').textContent = '조회 결과는 선택한 검사 회차의 Tube 상세 데이터를 기준으로 표시됩니다.';
    el('execute-status').textContent = '생성한 SQL을 확인한 뒤 실행하세요.';
    el('result-note').textContent = '읽기 전용 · 최대 100행 · SQL 실행 제한 5초 · 생성 SQL 유효시간 15분';
    error('');
  }
  const selectedIds = () => [...el('equipment').querySelectorAll('input:checked')].map(i => Number(i.value));
  const selectedUnits = () => [...el('units').querySelectorAll('input:checked')].map(i => i.value);
  let scopeReady = false;
  const accessPattern = root.dataset.accessQuestionPattern ? new RegExp(root.dataset.accessQuestionPattern, 'i') : null;
  const accessQuestion = () => Boolean(accessPattern?.test(el('question').value));
  const helpQuestion = () => /^(?:도움말(?:\s*(?:알려\s*줘(?:요)?|보여\s*줘(?:요)?|알려\s*주세요|보여\s*주세요))?|사용법|예시\s*질문|샘플(?:\s*질문)?|help)[.!?。？！]*$/i.test(el('question').value.trim());
  const reportQuestion = () => /pdf|보고서|report/i.test(el('question').value) && !/요약|감육|두께|순위|횟수|통계|비교/.test(el('question').value);
  const fluidQuestion = () => /유체|fluid/i.test(el('question').value);
  const advancedQuestion = () => /회차\s*별|추이|증가|감육\s*속도|표본|재질|Plugging|IRIS\s*(?:적용\s*대상|미실시)|산정\s*불가/i.test(el('question').value);
  const equipmentQuestion = () => el('result-unit').value === 'equipment' || advancedQuestion();
  const frequencyQuestion = () => /열교환기|교환기|설비|튜브|전열관|tube/i.test(el('question').value) && /검사/.test(el('question').value) && /(?:제일|가장)\s*많|많이|횟수|빈도|건수/.test(el('question').value);
  const groupedCountQuestion = () => /감육/.test(el('question').value) && /교환기/.test(el('question').value) && /수량|개수|몇\s*대|대수|수\b|수[는를가]/.test(el('question').value) && /공정\s*별|라인\s*별|VCM1.*VCM2|구분/i.test(el('question').value);
  function setBusy(value, generating = false) {
    busy = value;
    root.querySelectorAll('#sql-equipment input, #sql-units input, #sql-mode, #sql-result-unit, #sql-filter, #sql-select-visible, #sql-clear-selection').forEach(control => { control.disabled = value; });
    el('inspection').disabled = value || accessQuestion() || equipmentQuestion() || fluidQuestion() || frequencyQuestion() || el('mode').value !== 'equipment' || selectedIds().length !== 1 || !scopeReady;
    el('question').disabled = value;
    root.querySelectorAll('[data-question]').forEach(b => { b.disabled = value; });
    el('generate').disabled = value || (accessQuestion() ? root.dataset.accessAudit !== 'true' :
      !scopeReady && !equipmentQuestion() && !frequencyQuestion() && !groupedCountQuestion() && !helpQuestion() && !reportQuestion() && !fluidQuestion());
    el('execute').disabled = value || !token;
    root.setAttribute('aria-busy', String(value));
    el('generate-spinner').toggleAttribute('hidden', !(value && generating));
    el('generate').setAttribute('aria-busy', String(value && generating));
    if (value) el(generating ? 'generate-status' : 'execute-status').textContent = generating ? (frequencyQuestion() ? 'SQL 생성 중… IRIS 검사 횟수 조회 조건을 적용합니다.' : 'SQL 생성 중… 최대 120초 소요됩니다.') : 'MariaDB에서 조회하고 있습니다.';
  }
  async function request(url, data) {
    const response = await fetch(url, {
      method:data ? 'POST' : 'GET', credentials:'same-origin',
      headers:data ? {'Content-Type':'application/json', 'X-CSRF-Token':root.dataset.csrf} : {},
      body:data ? JSON.stringify(data) : undefined
    });
    if (response.redirected) throw new Error('로그인 시간이 만료되었습니다. 새로고침 후 다시 로그인하세요.');
    const contentType = response.headers.get('content-type') || '';
    if (!contentType.includes('application/json')) throw new Error(response.status === 403 ? 'Text-to-SQL 및 검사 관리 조회 권한을 확인하세요.' : '요청을 처리하지 못했습니다. 페이지를 새로고침한 뒤 다시 시도하세요.');
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || '조회 요청에 실패했습니다.');
    return payload;
  }
  async function modelRequest(url, data, progress) {
    let payload = await request(url, {...data, async_model:true});
    if (!payload.model_job) return payload;
    const statusUrl = payload.model_job.status_url;
    if (typeof statusUrl !== 'string' || !/^\/(?!\/)/.test(statusUrl)) throw new Error('대기 요청 경로를 확인할 수 없습니다. 다시 요청하세요.');
    while (true) {
      const job = payload.model_job;
      if (job.state === 'succeeded') return job.result;
      if (job.state === 'failed') throw new Error(job.result.error || '모델 요청을 처리하지 못했습니다.');
      progress(job.message);
      await new Promise(resolve => setTimeout(resolve, 1000));
      payload = await request(statusUrl);
    }
  }
  async function scopeChanged() {
    reset(); const sequence = ++inspectionRequest;
    scopeReady = false;
    const unitMode = el('mode').value === 'unit', ids = selectedIds();
    el('units').hidden = !unitMode;
    el('equipment-picker').hidden = unitMode;
    el('selection-count').textContent = `${ids.length}대 선택`;
    el('inspection').replaceChildren(new Option('설비별 최근 유효 검사', ''));
    if (unitMode || ids.length !== 1) {
      scopeReady = unitMode ? selectedUnits().length > 0 : ids.length > 0;
      setBusy(false);
      el('generate-status').textContent = scopeReady ? '선택 범위의 최근 검사를 합쳐 분석합니다.' : '교환기 또는 공정을 선택하세요.';
      return;
    }
    el('inspection').replaceChildren(new Option('검사 회차를 불러오는 중입니다.', ''));
    setBusy(false);
    try {
      const payload = await request(`${root.dataset.inspectionsUrl}?exchanger_id=${ids[0]}`);
      if (sequence !== inspectionRequest) return;
      el('inspection').replaceChildren(new Option(payload.inspections.length ? '최근 유효 검사 (자동 선택)' : '유효한 검사 회차가 없습니다', ''));
      payload.inspections.forEach(row => {
        const date = (row.effective_date || '날짜 없음').slice(0, 10);
        el('inspection').add(new Option(`${date} · ${row.report_number || '보고서 번호 없음'} · 검사 #${row.iris_inspection_id}`, String(row.iris_inspection_id)));
      });
      scopeReady = payload.inspections.length > 0;
      setBusy(false);
      el('generate-status').textContent = scopeReady ? '질문을 입력하고 SQL을 생성하세요.' : '다른 교환기를 선택하세요.';
    } catch (exc) { if (sequence === inspectionRequest) { error(exc.message); setBusy(false); } }
  }
  el('equipment').addEventListener('change', scopeChanged);
  el('mode').addEventListener('change', scopeChanged);
  el('units').addEventListener('change', scopeChanged);
  el('filter').addEventListener('input', () => {
    const query = el('filter').value.trim().toLocaleLowerCase();
    el('equipment').querySelectorAll('label').forEach(row => { row.hidden = !row.textContent.toLocaleLowerCase().includes(query); });
  });
  el('select-visible').addEventListener('click', () => {
    el('equipment').querySelectorAll('label:not([hidden]) input').forEach(i => { i.checked = true; }); scopeChanged();
  });
  el('clear-selection').addEventListener('click', () => {
    el('equipment').querySelectorAll('input').forEach(i => { i.checked = false; }); scopeChanged();
  });
  el('inspection').addEventListener('change', reset);
  function questionChanged() {
    reset(); setBusy(false);
    if (helpQuestion()) el('generate-status').textContent = 'SQL 생성 버튼을 누르면 예시 질문과 사용 방법을 표시합니다.';
    else if (accessQuestion()) el('generate-status').textContent = root.dataset.accessAudit === 'true'
      ? '관리자 접근 이력 · 설비 선택 없이 사용자 ID와 기간을 지정할 수 있습니다.'
      : '사용자 접근 이력은 관리자만 조회할 수 있습니다.';
    else if (fluidQuestion()) el('generate-status').textContent = '현재 사양의 유체명별 설비 수·목록 · 기본 Shell·Tube 측별 구분 · 범위 미선택 시 PE·VCM1·VCM2 전체';
    else if (reportQuestion()) el('generate-status').textContent = '검사 보고서 PDF 조회 · 설비 코드 또는 선택 범위 기준 · 연도 입력 가능 · 기간 생략 시 전체 검사 이력';
    else if (frequencyQuestion()) el('generate-status').textContent = 'IRIS 검사 횟수 순위 · 기간 입력 가능 · 기간 생략 시 설비 최근 5년 / 튜브 전체 이력 · 범위 미선택 시 PE·VCM1·VCM2 전체';
    else if (advancedQuestion()) el('generate-status').textContent = '검사 비교·감육속도·표본·재질·적용 대상·생산팀 집계·회차별 추이 · 질문에 맞는 결과 단위로 조회합니다.';
    else if (groupedCountQuestion()) el('generate-status').textContent = '감육 조건별 공정별 열교환기 수 · 범위 미선택 시 PE·VCM1·VCM2 전체 · 기간 생략 시 설비별 최근 유효 검사';
  }
  el('question').addEventListener('input', questionChanged);
  el('result-unit').addEventListener('change', questionChanged);
  root.querySelectorAll('[data-question]').forEach(button => button.addEventListener('click', () => {
    el('question').value = button.dataset.question; questionChanged(); el('question').focus();
  }));
  el('question-form').addEventListener('submit', async event => {
    event.preventDefault(); if (busy) return;
    reset(); setBusy(true, true);
    try {
      const payload = await modelRequest(root.dataset.generateUrl, {
        ...((frequencyQuestion() || groupedCountQuestion()) && !(el('mode').value === 'unit' ? selectedUnits().length : selectedIds().length) ? {unit_codes:['PE','VCM1','VCM2']} :
          el('mode').value === 'unit' ? {unit_codes:selectedUnits()} : {exchanger_ids:selectedIds(), inspection_id:el('inspection').value ? Number(el('inspection').value) : null}),
        question:el('question').value, result_unit:el('result-unit').value
      }, message => { el('generate-status').textContent = message; });
      if (payload.query_kind === 'inspection_reports') {
        el('help-title').textContent = 'IRIS 검사 보고서 PDF';
        el('help-guidance').textContent = `검사 보고서 ${payload.reports.length}건 · 링크를 누르면 새 탭에서 PDF를 엽니다. 페이지 연결이 없는 보고서는 첫 페이지부터 열립니다.${payload.missing_count ? ` PDF 파일 미연결 ${payload.missing_count}건.` : ''}${payload.limit_reached ? ' 최대 100건입니다. 설비나 기간을 좁혀 주세요.' : ''}`;
        payload.reports.forEach(report => {
          const item = document.createElement('li'), link = document.createElement('a');
          if (!/^\/(?!\/)/.test(report.url)) return;
          link.href = report.url; link.target = '_blank'; link.rel = 'noopener noreferrer';
          link.textContent = `${report.unit_code} · ${report.equipment_tag} · ${report.inspection_date || '날짜 없음'} · ${report.report_number || '검사 보고서'} · ${report.page ? report.page + '쪽' : '페이지 미연결'}`;
          item.append(link); el('help-examples').append(item);
        });
        el('help-panel').hidden = false;
        el('generate-status').textContent = payload.reports.length ? '검사 보고서 조회 완료. PDF 링크를 선택하세요.' : '조건에 맞는 검사 보고서 PDF가 없습니다.';
        el('empty').textContent = '검사 보고서 링크는 위 목록에서 확인하세요.';
        el('help-panel').scrollIntoView({block:'nearest'});
        return;
      }
      if(payload.query_kind === 'help') {
        el('help-guidance').textContent = payload.guidance;
        payload.examples.concat(payload.advanced_examples || []).forEach(question => {
          const item=document.createElement('li'), button=document.createElement('button');
          button.type='button'; button.textContent=question;
          button.addEventListener('click',()=>{el('question').value=question;questionChanged();el('question').focus();});
          item.append(button);el('help-examples').append(item);
        });
        el('help-panel').hidden=false;
        el('generate-status').textContent='예시 질문을 표시했습니다. 원하는 질문을 선택하세요.';
        el('help-panel').scrollIntoView({block:'nearest'});
        return;
      }
      token = payload.token; el('code').value = payload.proposal.sql;
      const settings = payload.settings;
      el('interpretation').textContent = '해석한 조건: ' + (payload.interpretation || (settings?.sides ?
        `현재 사양 · ${settings.sides.join(' / ')} · 유체 ${settings.fluid || '전체'} · ${settings.listing ? '설비별 1행' : '유체별 집계'}` :
        '선택한 설비·검사·기간 범위에 생성 SQL 조건 적용'));
      el('interpretation').hidden = false;
      el('parameters').textContent = JSON.stringify(payload.proposal.parameters);
      el('copy').disabled = false;
      el('generate-status').textContent = 'SQL 검증 완료. 내용을 확인한 뒤 실행하세요.';
      if (payload.query_kind === 'access_audit') {
        el('result-scope').textContent = payload.interpretation;
        return;
      }
      if (payload.query_kind === 'equipment_analysis') {
        const unitLabel={team:'생산팀별 1행',inspection:'검사 회차별 1행'}[payload.settings.result_unit] || '열교환기별 1행';
        el('result-scope').textContent = `${payload.equipment_list.length}대 범위 · ${unitLabel} · ${payload.settings.description || '수명·권고일은 현재 분석 화면의 기본 계산값 · 조건과 상위 개수는 분석값을 결합한 뒤 적용'}`;
        el('scope-list').textContent = payload.equipment_list.map(r => `${r.unit_code} · ${r.equipment_tag}`).join('\n');
        el('scope-details').hidden = false;
        return;
      }
      if (payload.query_kind === 'fluid_grouping') {
        el('result-scope').textContent = `${payload.equipment_list.length}대 · 현재 사양 · ${payload.settings.sides.join(' · ')} · ${payload.settings.listing ? '설비별 1행 · 설비를 선택하면 분석으로 이동' : payload.settings.by_unit ? '공정별 구분' : '선택 공정 합산'} · 유체 ${payload.settings.fluid || '전체'} · 검사 이력 유무와 관계없이 조회`;
        el('scope-list').textContent = payload.equipment_list.map(s => `${s.unit_code} · ${s.equipment_tag || s.equipment_code}`).join('\n');
        el('scope-details').hidden = false;
        return;
      }
      if (payload.query_kind === 'inspection_frequency') {
        el('result-scope').textContent = `${payload.period.all_history ? '전체 이력' : payload.period.start + ' ~ ' + payload.period.end} · ${payload.equipment_list.length}대 범위 · IRIS 검사 회차 수 내림차순 · 상위 ${payload.period.limit}${payload.period.target === 'tube' ? '개 튜브' : '대'} · 검사일 없으면 보고일 기준`;
        el('scope-list').textContent = payload.equipment_list.map(s => `${s.unit_code} · ${s.equipment_tag || s.equipment_code}`).join('\n');
        el('scope-details').hidden = false;
        return;
      }
      const scopes = payload.scopes || [{equipment:payload.equipment, inspection:payload.inspection}];
      const excluded = payload.excluded || [];
      const equipmentCount = new Set(scopes.map(s => s.equipment.heat_exchanger_id)).size;
      const periodText = payload.period ? `${payload.period.all_history ? '전체 이력' : payload.period.start + ' ~ ' + payload.period.end} · 검사일 없으면 보고일 기준 · ` : '';
      el('result-scope').textContent = `${periodText}${[...new Set(scopes.map(s => s.equipment.unit_code))].join(' · ')} · ${equipmentCount}대 / ${scopes.length}개 검사 회차 · 제외 ${excluded.length}대 · 선택된 검사 결과를 합쳐 집계합니다. 같은 튜브도 검사 회차가 다르면 별도 결과입니다.`;
      el('scope-list').textContent = scopes.map(s => `분석 · ${s.equipment.unit_code} ${s.equipment.equipment_tag || s.equipment.equipment_code} · 검사 #${s.inspection.iris_inspection_id}`).concat(excluded.map(s => `제외 · ${s.equipment.unit_code} ${s.equipment.equipment_tag || s.equipment.equipment_code} · ${s.reason}`)).join('\n');
      el('scope-details').hidden = false;
      if(payload.query_kind === 'wall_loss_exchanger_count') el('result-scope').textContent += ' · 감육 조건을 만족하는 유효 튜브가 하나 이상인 교환기를 공정별 1대씩 집계합니다.';
    } catch (exc) { error(exc.message); el('generate-status').textContent = 'SQL을 생성하지 못했습니다.'; }
    finally { setBusy(false); }
  });
  el('execute').addEventListener('click', async () => {
    if (busy || !token) return;
    error(''); setBusy(true); exportKey = null; el('export').disabled = true;
    charts?.clear('결과를 조회하고 있습니다.');
    el('result-table').hidden = true; el('empty').hidden = false; el('empty').textContent = '결과를 조회하고 있습니다.'; el('result-count').textContent = '조회 중';
    try {
      const {result} = await request(root.dataset.executeUrl, {token});
      exportKey = result.export_key; el('export').disabled = !exportKey;
      const table = el('result-table'), head = table.querySelector('thead'), body = table.querySelector('tbody');
      head.replaceChildren(); body.replaceChildren();
      const resultColumns = result.columns || Object.keys(result.rows[0] || {});
      const columns = ['wall_loss_exchanger_count','fluid_grouping','equipment_analysis','access_audit'].includes(result.query_kind) ? resultColumns : ['equipment_code', ...resultColumns.filter(column => column !== 'equipment_code')], header = document.createElement('tr');
      const combinedSummary = (result.scopes || []).length > 1 && result.rows.every(row => row.heat_exchanger_id == null);
      const numeric = new Set(columns.filter(column => result.rows.some(row => typeof row[column] === 'number')));
      columns.forEach(column => { const th = document.createElement('th'); th.scope = 'col'; th.textContent = column === 'equipment_code' && combinedSummary ? '열교환기 코드 (집계 대상)' : labels[column] || column; if (numeric.has(column)) th.className = 'sql-number'; header.append(th); });
      head.append(header);
      result.rows.forEach(row => {
        const tr = document.createElement('tr');
        columns.forEach(column => {
          const td = document.createElement('td'), value = row[column];
          if (value === null || value === undefined) { td.textContent = '—'; td.classList.add('sql-null'); }
          else if (typeof value === 'number') {
            const countOrId = /(?:_tubes|_count|_id)$/.test(column) || column === 'source_page';
            const decimals = /corrosion_rate/.test(column) ? 4 : !countOrId && /(?:loss|thickness|minimum_mm|location_mm)/.test(column) ? 2 : 0;
            td.textContent = new Intl.NumberFormat('ko-KR', {minimumFractionDigits:decimals, maximumFractionDigits:decimals || 6}).format(value);
          } else td.textContent = column === 'latest_inspection_date' ? String(value).slice(0,10) : String(value);
          if (numeric.has(column)) td.classList.add('sql-number');
          if (column === 'equipment_code') window.TextSqlLinks.equipmentCell(td, row, result, root.dataset);
          else window.TextSqlLinks.decorate(td, column, row, result, root.dataset);
          tr.append(td);
        }); body.append(tr);
      });
      table.hidden = !columns.length; el('empty').hidden = result.rows.length > 0;
      el('empty').textContent = '조건에 맞는 Tube 결과가 없습니다.';
      el('result-count').textContent = `${result.result_count.toLocaleString('ko-KR')}행`;
      el('execute-status').textContent = '조회가 완료되었습니다.';
      el('result-note').textContent = `${result.limit_reached ? '100행 제한에 도달했습니다. 조건을 좁혀 조회하세요. · ' : ''}결측값은 —로 표시합니다. 평균 감육률은 유효 Tube의 산술평균입니다. · 조회 ${new Date(result.generated_at).toLocaleString('ko-KR')}`;
      if (result.query_kind === 'access_audit') {
        el('empty').textContent = '조건에 맞는 사용자 이력 또는 권한 정보가 없습니다.';
        el('result-note').textContent = result.limit_reached ? '최대 100행입니다. 기간 또는 사용자 조건을 좁혀 주세요.' : result.filter_description;
        charts?.clear('사용자 이용 현황과 권한은 위 표에서 확인하세요.');
        return;
      }
      if (result.query_kind === 'inspection_frequency') {
        el('empty').textContent = '선택 범위와 기간에 해당하는 IRIS 검사 이력이 없습니다.';
        el('result-note').textContent = result.period.target === 'tube'
          ? `설비·번들·튜브번호별 1행 · 유효 결과를 검사 ID별 1회 집계 · 대체된 검사 제외 · 동률은 공정·설비 태그·설비 ID·번들·튜브번호순 · 최대 ${result.period.limit}개`
          : `IRIS 검사 ID별 1회 집계 · 대체된 검사 제외 · 동률은 최근 검사일, 설비 ID 순 · 최대 ${result.period.limit}대`;
      }
      if(result.query_kind === 'wall_loss_exchanger_count') {
        el('result-note').textContent = '유효 결과 중 감육 조건에 맞는 튜브가 하나 이상인 열교환기 수 · 튜브·회차가 여러 개여도 교환기별 1대 · 선택한 공정에 해당 교환기가 없으면 0대 · 제외 설비는 분석 대상·제외 설비에서 확인';
      }
      if (result.query_kind === 'fluid_grouping') {
        el('empty').textContent = '조건에 맞는 유체 사양이 없습니다.';
        el('result-note').textContent = `${result.limit_reached ? '최대 500행입니다. 범위를 좁혀 주세요. · ' : ''}현재 사양 기준 · 공백·대소문자 정규화 · S:STEAM은 STEAM으로 분류 · 미등록 별도 표시 · 같은 설비는 유체·측·공정 그룹 안에서 1대 · Shell과 Tube 양쪽에 해당하면 각각 집계`;
        if (result.settings?.listing) el('result-note').textContent = '설비별 1행 · 같은 설비의 해당 측·유체는 한 행에 표시 · 설비 링크에서 분석 확인 · S:STEAM은 STEAM으로 분류 · 현재 사양 기준 · 최대 500행';
      }
      if (result.query_kind === 'equipment_analysis') {
        el('empty').textContent = '조건에 맞는 열교환기가 없습니다.';
        const unitLabel={team:'개 생산팀',inspection:'회 검사'}[result.result_unit] || '대';
        el('result-note').textContent = result.query_mode
          ? `조건 일치 ${result.matched_count}${unitLabel} · 표시 ${result.result_count}행 · ${result.basis_note}${Object.keys(result.diagnostics || {}).length ? ' · 판정 제외: '+Object.entries(result.diagnostics).map(([reason,count])=>`${reason} ${count}대`).join(', ') : ''}`
          : `조건 일치 ${result.matched_count}대 · 표시 ${result.result_count}대 · 현재 분석 화면의 기본 계산 기준 · 감육률은 유효 분석 튜브의 최대값 · 검사 권고일은 실측 최초 도달 기준 · 미산정은 0년이 아닙니다.`;
        summaryToken = result.summary_token;
        showCommentary(summaryToken, ++resultVersion);
      }
      try { charts?.setResult(result); }
      catch (_) { charts?.clear('차트를 표시하지 못했습니다. 위 결과 표를 확인하세요.'); }
    } catch (exc) { charts?.clear('조회에 실패해 차트를 표시하지 않습니다.'); error(exc.message); el('execute-status').textContent = 'SQL을 실행하지 못했습니다.'; el('empty').textContent = '조회에 실패했습니다. 오류 내용을 확인한 뒤 다시 시도하세요.'; el('result-count').textContent = '실행 실패'; }
    finally { setBusy(false); }
  });
  el('copy').addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(el('code').value); el('execute-status').textContent = 'SQL을 복사했습니다.'; }
    catch (_) { el('code').focus(); el('code').select(); el('execute-status').textContent = '선택한 SQL을 Ctrl+C로 복사하세요.'; }
  });
  async function showCommentary(currentToken, version) {
    el('commentary-panel').hidden = false; el('commentary-retry').disabled = true;
    el('commentary-text').textContent = ''; el('commentary-model').textContent = '';
    el('commentary-status').textContent = '로컬 LLM이 조회 결과를 요약하고 있습니다. 표는 바로 확인할 수 있습니다.';
    try {
      const payload = await modelRequest(root.dataset.summaryUrl, {token:currentToken}, message => {
        if (version === resultVersion) el('commentary-status').textContent = message;
      });
      if (version !== resultVersion) return;
      el('commentary-text').replaceChildren();
      if (payload.commentary.sections) {
        payload.commentary.sections.forEach(section => {
          const heading = document.createElement('h3'); heading.textContent = section.title;
          el('commentary-text').append(heading);
          section.items.forEach(item => { const p = document.createElement('p'); p.textContent = item.text; el('commentary-text').append(p); });
        });
      } else el('commentary-text').textContent = payload.commentary.text;
      el('commentary-model').textContent = `${payload.commentary.model} · ${payload.commentary.scope || '조회 결과 없음'} · ${payload.commentary.method || '모델 요약은 분석 계산값을 변경하지 않습니다.'}`;
      el('commentary-status').textContent = payload.commentary.status === 'empty' ? '결과 없음' : '로컬 LLM 종합 의견';
    } catch (exc) {
      if (version === resultVersion) el('commentary-status').textContent = exc.message + ' 결과 표는 계속 확인할 수 있습니다.';
    } finally {
      if (version === resultVersion) el('commentary-retry').disabled = false;
    }
  }
  el('commentary-retry').addEventListener('click', () => { if (summaryToken) showCommentary(summaryToken, resultVersion); });
  el('export').addEventListener('click', async () => {
    if (!exportKey || busy) return;
    el('export').disabled = true;
    const version = resultVersion;
    try {
      const response = await fetch(root.dataset.exportUrl, {method:'POST', credentials:'same-origin',
        headers:{'Content-Type':'application/json','X-CSRF-Token':root.dataset.csrf},body:JSON.stringify({key:exportKey})});
      if (!response.ok || response.redirected || !response.headers.get('content-type')?.includes('spreadsheetml')) {
        const payload = await response.json().catch(() => ({}));
        throw new Error(payload.error || 'Excel 내보내기에 실패했습니다. 다시 조회하세요.');
      }
      const blob = await response.blob();
      if (version !== resultVersion) return;
      const url = URL.createObjectURL(blob), link = document.createElement('a');
      link.href = url; link.download = 'text-to-sql.xlsx'; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (exc) { if (version === resultVersion) error(exc.message); }
    finally { if (version === resultVersion) el('export').disabled = !exportKey; }
  });
})();
