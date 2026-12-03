(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const row = (k, v, cls) => { const li = document.createElement('li'); const a = document.createElement('span'); a.textContent = k; const b = document.createElement('span'); b.textContent = v; if (cls) b.className = cls; li.append(a, b); return li; };
  const fill = (id, rows) => $(id).replaceChildren(...rows.map(r => row(...r)));
  const STATE = { FRESH: 'mới', STALE: 'CŨ (giao dịch mới là tạm)', EXPIRED: 'HẾT HẠN (không bắt đầu được)' };
  async function tick() {
    let s;
    try { s = await (await fetch('/standby/v1/status', { cache: 'no-store' })).json(); }
    catch (_) { $('updated').textContent = 'Mất kết nối dịch vụ standby'; return; }
    const j = s.journal;
    fill('journal', [
      ['Trạng thái ghi', j.read_only_reason ? 'KHÓA GHI: ' + j.read_only_reason : 'Bình thường', j.read_only_reason ? 'st-REJECTED' : 'st-CONFIRMED_LOCAL'],
      ['Số sự kiện', String(j.count)], ['Seq lớn nhất', String(j.max_seq)],
      ['Đã ghi / tạm / từ chối', [j.by_status.CONFIRMED_LOCAL || 0, j.by_status.PROVISIONAL || 0, j.by_status.REJECTED || 0].join(' / ')],
      ['Dung lượng trống', Math.round(j.free_mb) + ' MB (dự trữ ' + j.min_free_mb + ' MB)'],
      ['Digest chuỗi hash', j.digest.slice(0, 16) + '…'],
    ]);
    fill('snapshot', s.snapshot ? [
      ['Phiên bản', String(s.snapshot.version)], ['Phát hành', new Date(s.snapshot.issued_at).toLocaleString('vi-VN')],
      ['Tuổi', Math.round(s.snapshot.age_s / 60) + ' phút'], ['Tình trạng', STATE[s.snapshot.state] || s.snapshot.state, 'st-' + (s.snapshot.state === 'FRESH' ? 'CONFIRMED_LOCAL' : 'PROVISIONAL')],
      ['Nhân viên / công đoạn', s.snapshot.employees + ' / ' + s.snapshot.operations], ['Trạm được cấp quyền', s.snapshot.stations_granted.join(', ') || '—'],
      ['Lỗi tải gần nhất', s.last_snapshot_error || '—'],
    ] : [['Snapshot', 'Chưa có dữ liệu đã ký', 'st-REJECTED']]);
    fill('stations', s.stations.length ? s.stations.map(x => [x.station_code, x.mode + ' · ' + (x.ownership === 'VERIFIED' ? 'quyền trạm epoch ' + x.epoch : 'CHƯA xác minh quyền trạm') + ' · ' + x.activated_by, x.mode === 'EMERGENCY' ? 'st-REJECTED' : 'st-PROVISIONAL']) : [['Tất cả trạm', 'Chế độ thường (ghi trực tiếp Main)', 'st-CONFIRMED_LOCAL']]);
    const ss = j.by_sync_state || {};
    fill('sync', [['Chờ gửi', String((ss.PENDING || 0) + (ss.RETRY || 0))], ['Main đã áp', String(ss.APPLIED || 0)], ['Main cách ly (chờ duyệt)', String(ss.QUARANTINED || 0)],
      ['Đã ghi nhận (từ chối tại chỗ)', String(ss.RECORDED || 0)], ['Sao lưu gần nhất', s.last_backup && s.last_backup.path ? s.last_backup.events + ' sự kiện · ' + s.last_backup.sha256.slice(0, 12) + '…' : '—']]);
    $('updated').textContent = 'Cập nhật ' + new Date().toLocaleTimeString('vi-VN');
  }
  tick(); setInterval(tick, 5000);
})();
