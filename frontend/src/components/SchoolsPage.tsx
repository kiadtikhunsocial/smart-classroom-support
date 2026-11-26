import React, { useState, useEffect, useMemo } from 'react';
import ModalOverlay from './ModalOverlay';
import ConfirmDialog from './ConfirmDialog';
import { api } from '../api/client';
import '../styles/schools.css';

const STATUS_OPTIONS = ['new', 'assigned', 'in_progress', 'pending', 'waiting_parts', 'waiting_user', 'resolved', 'closed', 'cancelled'];

const STATUS_LABELS: Record<string, string> = {
  new: 'รอรับเรื่อง',
  assigned: 'มอบหมายแล้ว',
  in_progress: 'กำลังซ่อม',
  pending: 'รอภายนอก',
  waiting_parts: 'รออะไหล่',
  waiting_user: 'รอผู้ใช้',
  resolved: 'ซ่อมเสร็จ',
  closed: 'ปิดงาน',
  cancelled: 'ยกเลิก',
};

// งานที่ยังไม่จบ — ตรงกับ open_ticket_count ฝั่ง API (new + dispatch.OPEN_STATUSES)
const OPEN_STATUSES = new Set(['new', 'assigned', 'in_progress', 'pending', 'waiting_parts', 'waiting_user']);

const PRIORITY_LABELS: Record<string, string> = { low: 'ต่ำ', normal: 'ปกติ', high: 'สูง', critical: 'วิกฤต' };

const DEVICE_STATUS: Record<string, { label: string; badge: string }> = {
  active: { label: 'ใช้งาน', badge: 'in_progress' },
  inactive: { label: 'ไม่ใช้งาน', badge: 'pending' },
  decommissioned: { label: 'ปลดระวาง', badge: 'closed' },
};

type SortKey = 'name' | 'open' | 'devices';

const fmt = (n: unknown) => Number(n || 0).toLocaleString('th-TH');

/** ตัวอักษรแรกของชื่อ (ข้าม "โรงเรียน") ใช้เป็นสัญลักษณ์การ์ด */
function schoolInitial(org: any): string {
  const base = String(org.short_name || org.name || org.code || '?').replace(/^โรงเรียน\s*/, '').trim();
  return Array.from(base)[0] || '?';
}

const Icon = {
  back: <path d="M19 12H5M12 19l-7-7 7-7" />,
  plus: <path d="M12 5v14M5 12h14" />,
  refresh: <><path d="M21 12a9 9 0 11-3.5-7.1" /><path d="M21 3v6h-6" /></>,
  search: <><circle cx="11" cy="11" r="7" /><path d="M20 20l-3.5-3.5" /></>,
  close: <path d="M18 6L6 18M6 6l12 12" />,
  arrow: <path d="M5 12h14M13 6l6 6-6 6" />,
  school: <><path d="M3 10l9-6 9 6" /><path d="M5 10v9h14v-9" /><path d="M10 19v-5h4v5" /></>,
  device: <><rect x="3" y="4" width="18" height="12" rx="2" /><path d="M8 20h8M12 16v4" /></>,
  ticket: <><path d="M4 7a2 2 0 012-2h12a2 2 0 012 2v3a2 2 0 000 4v3a2 2 0 01-2 2H6a2 2 0 01-2-2v-3a2 2 0 000-4z" /></>,
  alert: <><circle cx="12" cy="12" r="9" /><path d="M12 7v6M12 16.5v.5" /></>,
  check: <><circle cx="12" cy="12" r="9" /><path d="M8 12l3 3 5-6" /></>,
};

function Svg({ d, size = 16 }: { d: React.ReactNode; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {d}
    </svg>
  );
}

// ─── หน้ารายการโรงเรียน (owner / super_admin) ─────────────────────────────
export default function SchoolsPage({ onSelectSchool, onBack }: {
  onSelectSchool: (orgId: number) => void;
  onBack: () => void;
}) {
  const [orgs, setOrgs] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [form, setForm] = useState({ code: '', name: '', short_name: '' });
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState<SortKey>('open');
  const [onlyOpen, setOnlyOpen] = useState(false);

  const load = () => {
    setLoading(true);
    setError(null);
    api.listOrganizations()
      .then(setOrgs)
      .catch((e) => setError(e.message || 'โหลดข้อมูลไม่สำเร็จ'))
      .finally(() => setLoading(false));
  };

  useEffect(() => { load(); }, []);

  const totals = useMemo(() => orgs.reduce((acc, org) => ({
    devices: acc.devices + Number(org.device_count || 0),
    tickets: acc.tickets + Number(org.ticket_count || 0),
    open: acc.open + Number(org.open_ticket_count || 0),
    busy: acc.busy + (Number(org.open_ticket_count || 0) > 0 ? 1 : 0),
  }), { devices: 0, tickets: 0, open: 0, busy: 0 }), [orgs]);

  const visibleOrgs = useMemo(() => {
    const q = query.trim().toLocaleLowerCase();
    const list = orgs.filter((org) =>
      (!onlyOpen || Number(org.open_ticket_count || 0) > 0)
      && `${org.name} ${org.short_name || ''} ${org.code}`.toLocaleLowerCase().includes(q));
    const byName = (a: any, b: any) => String(a.name).localeCompare(String(b.name), 'th');
    return list.sort((a, b) => {
      if (sort === 'open') return Number(b.open_ticket_count || 0) - Number(a.open_ticket_count || 0) || byName(a, b);
      if (sort === 'devices') return Number(b.device_count || 0) - Number(a.device_count || 0) || byName(a, b);
      return byName(a, b);
    });
  }, [orgs, query, sort, onlyOpen]);

  const closeForm = () => { setShowForm(false); setFormError(null); };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.code.trim() || !form.name.trim()) { setFormError('กรุณากรอกรหัสโรงเรียนและชื่อโรงเรียน'); return; }
    setSaving(true);
    setFormError(null);
    try {
      await api.createOrganization({
        code: form.code.trim().toUpperCase(),
        name: form.name.trim(),
        short_name: form.short_name.trim() || undefined,
      });
      closeForm();
      setForm({ code: '', name: '', short_name: '' });
      load();
    } catch (err: any) {
      setFormError(err.message || 'เพิ่มโรงเรียนไม่สำเร็จ');
    } finally {
      setSaving(false);
    }
  };

  const hasFilter = query.trim() !== '' || onlyOpen;

  return (
    <div className="page-content schools-page">
      <div className="top-bar">
        <div className="top-bar-title-group">
          <button className="btn btn-ghost btn-icon" onClick={onBack} aria-label="กลับ"><Svg d={Icon.back} size={18} /></button>
          <div>
            <h1 className="top-bar-title">โรงเรียน</h1>
            <span className="top-bar-subtitle">ภาพรวมและสถานะงานซ่อมของทุกโรงเรียน</span>
          </div>
        </div>
        <div className="top-bar-actions">
          <button className="btn btn-ghost btn-icon" onClick={load} aria-label="โหลดใหม่" title="โหลดใหม่" disabled={loading}>
            <Svg d={Icon.refresh} />
          </button>
          <button className="btn btn-primary sc-btn-icon" onClick={() => setShowForm(true)}>
            <Svg d={Icon.plus} size={15} /> เพิ่มโรงเรียน
          </button>
        </div>
      </div>

      {error && (
        <div className="sc-alert" role="alert">
          <span>{error}</span>
          <button type="button" className="btn btn-ghost btn-sm" onClick={load}>ลองใหม่</button>
        </div>
      )}

      {showForm && (
        <ModalOverlay label="เพิ่มโรงเรียนใหม่" onClose={closeForm}>
          <div className="repair-panel sc-modal">
            <div className="repair-panel-header">
              <div>
                <h3 className="repair-panel-title">เพิ่มโรงเรียนใหม่</h3>
                <p className="sc-modal-sub">เพิ่มแล้วสามารถลงทะเบียนอุปกรณ์และสร้าง QR ให้โรงเรียนนี้ได้ทันที</p>
              </div>
              <button className="repair-panel-close" onClick={closeForm} aria-label="ปิด" title="ปิด"><Svg d={Icon.close} /></button>
            </div>
            <div className="repair-panel-body">
              <form onSubmit={handleCreate} className="sc-form">
                <div className="form-group">
                  <label className="form-label" htmlFor="sc-name">ชื่อโรงเรียน <span className="sc-req">*</span></label>
                  <input id="sc-name" className="form-input" value={form.name} autoFocus
                    onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="เช่น โรงเรียนบ้านทุ่งสุข" />
                </div>
                <div className="sc-form-row">
                  <div className="form-group">
                    <label className="form-label" htmlFor="sc-code">รหัสโรงเรียน <span className="sc-req">*</span></label>
                    <input id="sc-code" className="form-input sc-mono" value={form.code}
                      onChange={(e) => setForm({ ...form, code: e.target.value.toUpperCase().replace(/[^A-Z0-9_-]/g, '') })}
                      placeholder="SCHTS" maxLength={20} />
                  </div>
                  <div className="form-group">
                    <label className="form-label" htmlFor="sc-short">ชื่อย่อ</label>
                    <input id="sc-short" className="form-input" value={form.short_name}
                      onChange={(e) => setForm({ ...form, short_name: e.target.value })} placeholder="ทุ่งสุข" />
                  </div>
                </div>
                <p className="sc-hint">
                  รหัสโรงเรียนจะเป็นส่วนแรกของรหัสอุปกรณ์ เช่น <code>{(form.code || 'SCHTS')}-B1-101-DISP-01</code> — ใช้อักษรอังกฤษพิมพ์ใหญ่และตัวเลข
                </p>
                {formError && <div className="sc-alert sc-alert-inline" role="alert">{formError}</div>}
                <div className="sc-form-actions">
                  <button type="button" className="btn btn-ghost" onClick={closeForm}>ยกเลิก</button>
                  <button type="submit" className="btn btn-primary" disabled={saving}>{saving ? 'กำลังเพิ่ม…' : 'เพิ่มโรงเรียน'}</button>
                </div>
              </form>
            </div>
          </div>
        </ModalOverlay>
      )}

      <div className="sc-summary" aria-label="ภาพรวมโรงเรียน">
        <div className="sc-stat"><span className="sc-stat-icon"><Svg d={Icon.school} size={18} /></span><div><small>โรงเรียน</small><strong>{loading ? '–' : fmt(orgs.length)}</strong></div></div>
        <div className="sc-stat"><span className="sc-stat-icon"><Svg d={Icon.device} size={18} /></span><div><small>อุปกรณ์ที่ลงทะเบียน</small><strong>{loading ? '–' : fmt(totals.devices)}</strong></div></div>
        <div className={`sc-stat${totals.open > 0 ? ' is-warn' : ''}`}><span className="sc-stat-icon"><Svg d={Icon.alert} size={18} /></span><div><small>งานซ่อมค้าง</small><strong>{loading ? '–' : fmt(totals.open)}</strong><em>{loading ? '' : `${totals.busy} โรงเรียน`}</em></div></div>
        <div className="sc-stat"><span className="sc-stat-icon"><Svg d={Icon.ticket} size={18} /></span><div><small>ใบงานทั้งหมด</small><strong>{loading ? '–' : fmt(totals.tickets)}</strong></div></div>
      </div>

      <div className="sc-toolbar">
        <label className="sc-search">
          <Svg d={Icon.search} />
          <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="ค้นหาชื่อ ชื่อย่อ หรือรหัสโรงเรียน" aria-label="ค้นหาโรงเรียน" />
        </label>
        <div className="sc-toolbar-right">
          <button type="button" className={`sc-chip${onlyOpen ? ' is-active' : ''}`} aria-pressed={onlyOpen} onClick={() => setOnlyOpen((v) => !v)}>
            เฉพาะที่มีงานค้าง
          </button>
          <select className="form-select sc-sort" value={sort} onChange={(e) => setSort(e.target.value as SortKey)} aria-label="เรียงลำดับ">
            <option value="open">เรียง: งานค้างมากสุด</option>
            <option value="devices">เรียง: อุปกรณ์มากสุด</option>
            <option value="name">เรียง: ชื่อ ก–ฮ</option>
          </select>
        </div>
      </div>

      {loading ? (
        <div className="sc-grid" aria-busy="true" aria-label="กำลังโหลดโรงเรียน">
          {Array.from({ length: 6 }).map((_, i) => <div key={i} className="sc-card sc-card-skeleton" />)}
        </div>
      ) : orgs.length === 0 ? (
        <div className="sc-empty">
          <span className="sc-empty-icon"><Svg d={Icon.school} size={28} /></span>
          <strong>ยังไม่มีโรงเรียนในระบบ</strong>
          <p>เริ่มจากเพิ่มโรงเรียนแรก แล้วลงทะเบียนอุปกรณ์ในหน้า "อุปกรณ์"</p>
          <button className="btn btn-primary sc-btn-icon" onClick={() => setShowForm(true)}><Svg d={Icon.plus} size={15} /> เพิ่มโรงเรียน</button>
        </div>
      ) : visibleOrgs.length === 0 ? (
        <div className="sc-empty">
          <strong>ไม่พบโรงเรียนที่ตรงกับเงื่อนไข</strong>
          {hasFilter && <button className="btn btn-ghost" onClick={() => { setQuery(''); setOnlyOpen(false); }}>ล้างตัวกรอง</button>}
        </div>
      ) : (
        <>
          <p className="sc-count">แสดง {visibleOrgs.length} จาก {orgs.length} โรงเรียน</p>
          <div className="sc-grid">
            {visibleOrgs.map((org) => {
              const open = Number(org.open_ticket_count || 0);
              return (
                <button type="button" key={org.id} className={`sc-card${open > 0 ? ' has-open' : ''}`} onClick={() => onSelectSchool(org.id)}>
                  <div className="sc-card-head">
                    <span className="sc-avatar" aria-hidden="true">{schoolInitial(org)}</span>
                    <div className="sc-card-title">
                      <strong>{org.name}</strong>
                      <span><code>{org.code}</code>{org.short_name ? ` · ${org.short_name}` : ''}</span>
                    </div>
                  </div>
                  <span className={`sc-pill ${open > 0 ? 'is-warn' : 'is-ok'}`}>
                    <Svg d={open > 0 ? Icon.alert : Icon.check} size={13} />
                    {open > 0 ? `งานค้าง ${fmt(open)} ใบ` : 'ไม่มีงานค้าง'}
                  </span>
                  <dl className="sc-card-stats">
                    <div><dt>อุปกรณ์</dt><dd>{fmt(org.device_count)}</dd></div>
                    <div><dt>ใบงานทั้งหมด</dt><dd>{fmt(org.ticket_count)}</dd></div>
                  </dl>
                  <span className="sc-card-link">เปิดดูโรงเรียน <Svg d={Icon.arrow} size={15} /></span>
                </button>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}

// ─── หน้ารายโรงเรียน (ดู + จัดการ ticket เร็ว) ──────────────
export function SchoolAdminView({ orgId, onBack, canDelete }: {
  orgId: number;
  onBack: () => void;
  canDelete?: boolean;
}) {
  const [org, setOrg] = useState<any | null>(null);
  const [tickets, setTickets] = useState<any[]>([]);
  const [devices, setDevices] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [updating, setUpdating] = useState<string | null>(null);
  const [actionError, setActionError] = useState('');
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [statusFilter, setStatusFilter] = useState('open');
  const [deviceTypeFilter, setDeviceTypeFilter] = useState('');
  const [search, setSearch] = useState('');
  const [view, setView] = useState<'tickets' | 'devices'>('tickets');

  const fetchAll = () => Promise.all([
    api.getOrgStats(orgId),
    api.listAllTickets({ organization_id: orgId }),
    api.listAllDevices(orgId),
  ]).then(([o, t, d]) => { setOrg(o); setTickets(t); setDevices(d); });

  const load = () => {
    setLoading(true);
    setLoadError('');
    fetchAll()
      .catch((e: any) => setLoadError(e?.message || 'โหลดข้อมูลโรงเรียนไม่สำเร็จ'))
      .finally(() => setLoading(false));
  };

  useEffect(() => { load(); }, [orgId]);

  const deleteSchool = async () => {
    setDeleting(true); setActionError('');
    try { await api.deleteOrganization(orgId); onBack(); }
    catch (err: any) { setActionError(err?.message || 'ลบโรงเรียนไม่สำเร็จ'); setConfirmDelete(false); }
    finally { setDeleting(false); }
  };

  const handleStatusChange = async (ticketId: string, newStatus: string) => {
    if (!newStatus) return;
    setUpdating(ticketId);
    setActionError('');
    try {
      await api.updateStatus(ticketId, { status: newStatus, author_name: 'ผู้ดูแลระบบ', force: true });
      await fetchAll();
    } catch (e: any) {
      setActionError('อัปเดตสถานะไม่สำเร็จ: ' + (e.message || ''));
    } finally {
      setUpdating(null);
    }
  };

  const byStatus: Record<string, number> = org?.by_status || {};
  const doneCount = Number(byStatus.resolved || 0) + Number(byStatus.closed || 0);
  const openCount = tickets.filter((t) => OPEN_STATUSES.has(t.status)).length;
  const q = search.trim().toLocaleLowerCase();

  const filteredTickets = tickets.filter((t) => {
    if (statusFilter === 'open' && !OPEN_STATUSES.has(t.status)) return false;
    if (statusFilter && statusFilter !== 'open' && t.status !== statusFilter) return false;
    if (!q) return true;
    return `${t.ticket_id} ${t.title || ''} ${t.device_id || ''} ${t.device_label || ''} ${t.reporter_name || ''}`.toLocaleLowerCase().includes(q);
  });

  // ─── หมวดหมู่อุปกรณ์ของโรงเรียนนี้ + จำนวนแต่ละหมวด (มาก → น้อย) ───
  const UNKNOWN_DEVICE_TYPE = 'ไม่ระบุประเภท';
  const deviceTypeCounts = devices.reduce<Record<string, number>>((acc, d) => {
    const t = d.device_type || UNKNOWN_DEVICE_TYPE;
    acc[t] = (acc[t] || 0) + 1;
    return acc;
  }, {});
  const deviceTypeOptions = Object.keys(deviceTypeCounts).sort(
    (a, b) => deviceTypeCounts[b] - deviceTypeCounts[a] || a.localeCompare(b, 'th'),
  );
  const activeDeviceType = deviceTypeOptions.includes(deviceTypeFilter) ? deviceTypeFilter : '';
  const visibleDevices = devices.filter((d) => {
    if (activeDeviceType && (d.device_type || UNKNOWN_DEVICE_TYPE) !== activeDeviceType) return false;
    if (!q) return true;
    return `${d.device_id} ${d.device_type || ''} ${d.brand || ''} ${d.model || ''} ${d.room_name || ''} ${d.room_code || ''}`.toLocaleLowerCase().includes(q);
  });

  const switchView = (next: 'tickets' | 'devices') => { setView(next); setSearch(''); };

  return (
    <div className="page-content schools-page">
      <div className="top-bar">
        <div className="top-bar-title-group">
          <button className="btn btn-ghost btn-icon" onClick={onBack} aria-label="กลับไปรายชื่อโรงเรียน"><Svg d={Icon.back} size={18} /></button>
          <span className="sc-avatar sc-avatar-lg" aria-hidden="true">{org ? schoolInitial(org) : '·'}</span>
          <div>
            <h1 className="top-bar-title">{org?.name || 'โรงเรียน'}</h1>
            <span className="top-bar-subtitle">{org?.code ? <code>{org.code}</code> : 'กำลังโหลด…'}</span>
          </div>
        </div>
        <div className="top-bar-actions">
          <button className="btn btn-ghost sc-btn-icon" onClick={load} disabled={loading}><Svg d={Icon.refresh} size={15} /> รีเฟรช</button>
        </div>
      </div>

      {loadError && <div className="sc-alert" role="alert"><span>{loadError}</span><button type="button" className="btn btn-ghost btn-sm" onClick={load}>ลองใหม่</button></div>}
      {actionError && <div className="sc-alert" role="alert"><span>{actionError}</span></div>}

      <div className="sc-summary">
        <div className={`sc-stat${openCount > 0 ? ' is-warn' : ''}`}><span className="sc-stat-icon"><Svg d={Icon.alert} size={18} /></span><div><small>งานค้าง</small><strong>{loading ? '–' : fmt(openCount)}</strong></div></div>
        <div className="sc-stat is-ok"><span className="sc-stat-icon"><Svg d={Icon.check} size={18} /></span><div><small>ซ่อมเสร็จ/ปิดงาน</small><strong>{loading ? '–' : fmt(doneCount)}</strong></div></div>
        <div className="sc-stat"><span className="sc-stat-icon"><Svg d={Icon.ticket} size={18} /></span><div><small>ใบงานทั้งหมด</small><strong>{loading ? '–' : fmt(org?.total_tickets)}</strong></div></div>
        <div className="sc-stat"><span className="sc-stat-icon"><Svg d={Icon.device} size={18} /></span><div><small>อุปกรณ์</small><strong>{loading ? '–' : fmt(devices.length)}</strong></div></div>
      </div>

      <div className="sc-panel">
        <div className="sc-panel-head">
          <div className="sc-tabs" role="tablist" aria-label="มุมมอง">
            <button role="tab" aria-selected={view === 'tickets'} className={view === 'tickets' ? 'is-active' : ''} onClick={() => switchView('tickets')}>
              ใบงานซ่อม <span>{tickets.length}</span>
            </button>
            <button role="tab" aria-selected={view === 'devices'} className={view === 'devices' ? 'is-active' : ''} onClick={() => switchView('devices')}>
              อุปกรณ์ <span>{devices.length}</span>
            </button>
          </div>
          <div className="sc-panel-tools">
            <label className="sc-search sc-search-sm">
              <Svg d={Icon.search} size={15} />
              <input type="search" value={search} onChange={(e) => setSearch(e.target.value)}
                placeholder={view === 'tickets' ? 'ค้นหาเลขใบงาน หัวข้อ ผู้แจ้ง' : 'ค้นหารหัส รุ่น ห้อง'} aria-label="ค้นหา" />
            </label>
            {view === 'tickets' && (
              <select className="form-select sc-sort" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} aria-label="กรองสถานะ">
                <option value="open">เฉพาะงานค้าง</option>
                <option value="">ทุกสถานะ</option>
                {STATUS_OPTIONS.map((s) => <option key={s} value={s}>{STATUS_LABELS[s]} ({byStatus[s] || 0})</option>)}
              </select>
            )}
          </div>
        </div>

        {view === 'devices' && !loading && deviceTypeOptions.length > 0 && (
          <div className="dev-type-chips sc-type-chips" role="group" aria-label="หมวดหมู่อุปกรณ์">
            <button type="button" className={`dev-type-chip${activeDeviceType ? '' : ' is-active'}`} aria-pressed={!activeDeviceType} onClick={() => setDeviceTypeFilter('')}>
              ทุกหมวดหมู่<span className="dev-type-chip-count">{devices.length}</span>
            </button>
            {deviceTypeOptions.map((t) => (
              <button key={t} type="button" className={`dev-type-chip${activeDeviceType === t ? ' is-active' : ''}`} aria-pressed={activeDeviceType === t}
                onClick={() => setDeviceTypeFilter(activeDeviceType === t ? '' : t)}>
                {t}<span className="dev-type-chip-count">{deviceTypeCounts[t]}</span>
              </button>
            ))}
          </div>
        )}

        {loading ? (
          <div className="loading-state" style={{ padding: 40 }}><div className="spinner" /><span>กำลังโหลด…</span></div>
        ) : view === 'tickets' ? (
          filteredTickets.length === 0 ? (
            <div className="sc-empty sc-empty-flat">
              <strong>{statusFilter === 'open' && !q ? 'ไม่มีงานค้าง' : 'ไม่พบใบงาน'}</strong>
              <p>{statusFilter === 'open' && !q ? 'งานซ่อมของโรงเรียนนี้จัดการครบแล้ว' : 'ลองเปลี่ยนคำค้นหรือสถานะ'}</p>
              {statusFilter === 'open' && tickets.length > 0 && <button className="btn btn-ghost" onClick={() => setStatusFilter('')}>ดูใบงานทั้งหมด</button>}
            </div>
          ) : (
            <div className="table-wrap">
              <table className="data-table sc-table">
                <thead>
                  <tr><th>ใบงาน</th><th>อุปกรณ์</th><th>ผู้แจ้ง</th><th>ความเร่งด่วน</th><th>สถานะ</th><th>วันที่แจ้ง</th></tr>
                </thead>
                <tbody>
                  {filteredTickets.map((ticket) => (
                    <tr key={ticket.ticket_id}>
                      <td>
                        <div className="sc-cell-main">{ticket.title || '—'}</div>
                        <div className="sc-cell-sub table-id">{ticket.ticket_id}</div>
                      </td>
                      <td>
                        <div className="sc-cell-main">{ticket.device_label || ticket.device_type || ticket.device_id || '—'}</div>
                        {ticket.device_id && (ticket.device_label || ticket.device_type) && <div className="sc-cell-sub">{ticket.device_id}</div>}
                      </td>
                      <td>{ticket.reporter_name || '—'}</td>
                      <td><span className={`badge badge-priority-${ticket.priority}`}>{PRIORITY_LABELS[ticket.priority] || ticket.priority}</span></td>
                      <td>
                        <div className="sc-status-cell">
                          <select className={`form-select sc-status-select status-${ticket.status}`} value={ticket.status}
                            disabled={updating === ticket.ticket_id} aria-label={`สถานะใบงาน ${ticket.ticket_id}`}
                            onChange={(e) => handleStatusChange(ticket.ticket_id, e.target.value)}>
                            {STATUS_OPTIONS.map((s) => <option key={s} value={s}>{STATUS_LABELS[s]}</option>)}
                          </select>
                          {updating === ticket.ticket_id && <span className="spinner sc-spinner-sm" />}
                        </div>
                      </td>
                      <td className="sc-cell-date">
                        {new Date(ticket.created_at).toLocaleDateString('th-TH', { day: 'numeric', month: 'short', year: '2-digit' })}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        ) : devices.length === 0 ? (
          <div className="sc-empty sc-empty-flat"><strong>ยังไม่มีอุปกรณ์ในโรงเรียนนี้</strong><p>ลงทะเบียนอุปกรณ์ได้ที่เมนู "อุปกรณ์"</p></div>
        ) : visibleDevices.length === 0 ? (
          <div className="sc-empty sc-empty-flat"><strong>ไม่พบอุปกรณ์ที่ตรงกับเงื่อนไข</strong></div>
        ) : (
          <div className="table-wrap">
            <table className="data-table sc-table">
              <thead><tr><th>อุปกรณ์</th><th>ยี่ห้อ/รุ่น</th><th>ห้อง</th><th>สถานะ</th></tr></thead>
              <tbody>
                {visibleDevices.map((d) => {
                  const st = DEVICE_STATUS[d.status] || DEVICE_STATUS.decommissioned;
                  return (
                    <tr key={d.device_id}>
                      <td><div className="sc-cell-main">{d.device_type || 'ไม่ระบุประเภท'}</div><div className="sc-cell-sub table-id">{d.device_id}</div></td>
                      <td>{[d.brand, d.model].filter(Boolean).join(' ') || '—'}</td>
                      <td>{d.room_name || d.room_code || '—'}</td>
                      <td><span className={`badge badge-${st.badge}`}>{st.label}</span></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {canDelete && (
        <div className="sc-danger-zone">
          <div>
            <strong>ลบโรงเรียนนี้</strong>
            <p>ลบได้เฉพาะโรงเรียนที่ไม่มีอุปกรณ์หรือข้อมูลผูกอยู่ และกู้คืนไม่ได้</p>
          </div>
          <button className="btn btn-danger" disabled={deleting} onClick={() => setConfirmDelete(true)}>ลบโรงเรียน</button>
        </div>
      )}

      {confirmDelete && (
        <ConfirmDialog
          title="ลบโรงเรียน?"
          message={`ลบ "${org?.name || orgId}" ออกจากระบบ การลบนี้กู้คืนไม่ได้`}
          confirmLabel="ลบโรงเรียน"
          danger
          busy={deleting}
          onConfirm={() => void deleteSchool()}
          onCancel={() => setConfirmDelete(false)}
        />
      )}
    </div>
  );
}
