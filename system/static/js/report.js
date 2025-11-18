/**
 * report.js
 * Functions for generating detection reports and populating the report table.
 */

async function generateReport(options = { filter: 'today', start: null, end: null }) {
    try {
        const payload = {
            filter: options.filter || 'today',
            start: options.start || null,
            end: options.end || null
        };

        // show loading state
        const tbody = document.getElementById('reportData');
        if (tbody) {
            tbody.innerHTML = '<tr><td colspan="5">Loading...</td></tr>';
        }

        const res = await fetch('/api/reports', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });

        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.error || `HTTP ${res.status}`);
        }

        const data = await res.json();
        populateReportTable(data.rows || []);
        // Update total detections display. Prefer server summary if available.
        try {
            const totalEl = document.getElementById('reportTotalDetections');
            let total = 0;
            if (data && data.summary && typeof data.summary.totalDetections !== 'undefined') {
                total = data.summary.totalDetections;
            } else if (Array.isArray(data.rows)) {
                total = data.rows.reduce((acc, r) => acc + (r.count || 0), 0);
            }
            if (totalEl) totalEl.textContent = total;
        } catch (e) {
            console.warn('Could not update total detections UI', e);
        }
        // remember last options for exports
        window._lastReportOptions = payload;
    } catch (err) {
        console.error('Error generating report:', err);
        const tbody = document.getElementById('reportData');
        if (tbody) tbody.innerHTML = `<tr><td colspan="5" class="no-data">Failed to load report</td></tr>`;
        alert('Failed to generate report: ' + err.message);
    }
}

async function downloadXLSX() {
    const opts = window._lastReportOptions || { filter: 'today', start: null, end: null };
    try {
        const res = await fetch('/api/reports/xlsx', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(opts)
        });
        if (!res.ok) {
            const txt = await res.text().catch(()=>'');
            throw new Error('Failed to generate Excel: ' + res.status + ' ' + txt);
        }
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        const ts = new Date().toISOString().slice(0,19).replace('T','_');
        a.download = `detection_report_${ts}.xlsx`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
    } catch (e) {
        alert('Error generating Excel report: ' + e.message);
        console.error(e);
    }
}

window.downloadXLSX = downloadXLSX;

function downloadStyledExcel() {
    const rows = window._lastReportRows || [];
    if (!rows || rows.length === 0) {
        alert('No report data to export');
        return;
    }

    // compute total
    const total = rows.reduce((acc, r) => acc + (r.count || 0), 0);

    // Build HTML table with inline styles (Excel will open .xls HTML files)
    const style = `
        <style>
            table { border-collapse: collapse; font-family: Arial, Helvetica, sans-serif; }
            th { background: #2F80ED; color: white; padding: 8px 12px; text-align: left; }
            td { border: 1px solid #ddd; padding: 8px 12px; }
            .title { font-size: 16pt; font-weight: bold; padding: 6px 0; }
            .footer { font-weight: bold; background:#f4f6fb; }
        </style>`;

    let html = '<html><head><meta charset="utf-8"/>' + style + '</head><body>';
    html += `<div class="title">Detection Report</div>`;
    html += '<table><thead><tr>';
    html += '<th>Date</th><th>Common Name</th><th>Scientific Name</th><th>Count</th><th>Time</th>';
    html += '</tr></thead><tbody>';

    rows.forEach(r => {
        const time = formatTime24ToAmPm(r.time || '');
        html += `<tr><td>${r.date || ''}</td><td>${(r.species||'').replace(/</g,'&lt;')}</td><td>${(r.scientificName||'').replace(/</g,'&lt;')}</td><td style="text-align:center">${r.count||''}</td><td style="text-align:center">${time}</td></tr>`;
    });

    // footer total
    html += `<tr class="footer"><td colspan="3" style="text-align:right">Total Detections</td><td style="text-align:center">${total}</td><td></td></tr>`;

    html += '</tbody></table></body></html>';

    const blob = new Blob([html], { type: 'application/vnd.ms-excel;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const ts = new Date().toISOString().slice(0,19).replace('T','_');
    a.download = `detection_report_${ts}.xls`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
}

window.downloadStyledExcel = downloadStyledExcel;

function populateSummary(summary) {
    try {
        const totalEl = document.getElementById('summaryTotal');
        const speciesEl = document.getElementById('summarySpecies');
        const peakEl = document.getElementById('summaryPeak');
        const topEl = document.getElementById('summaryTop');
        if (totalEl) totalEl.textContent = summary.totalDetections != null ? summary.totalDetections : '0';
        if (speciesEl) speciesEl.textContent = summary.uniqueSpecies != null ? summary.uniqueSpecies : '0';
        if (peakEl) peakEl.textContent = summary.peakActivityTime || 'N/A';
        if (topEl) {
            if (Array.isArray(summary.topSpecies) && summary.topSpecies.length > 0) {
                topEl.textContent = summary.topSpecies.map(s => `${s.name} (${s.count})`).join(', ');
            } else {
                topEl.textContent = '-';
            }
        }
    } catch (e) {
        console.warn('Failed to populate summary', e);
    }
}

function populateReportTable(rows) {
    const tbody = document.getElementById('reportData');
    if (!tbody) return;
    if (!rows || rows.length === 0) {
        tbody.innerHTML = '<tr><td colspan="5" class="no-data">No reports available</td></tr>';
        return;
    }

    // rows: [{ date: 'YYYY-MM-DD', species: 'Name', scientificName: '...', count: n, time: 'HH:MM', season: '...' }, ...]
    tbody.innerHTML = '';
    rows.forEach(r => {
        const tr = document.createElement('tr');
        const tdDate = document.createElement('td'); tdDate.textContent = r.date || '';
        const tdSpecies = document.createElement('td'); tdSpecies.textContent = r.species || '';
        const tdScientific = document.createElement('td'); tdScientific.textContent = r.scientificName || '';
        const tdCount = document.createElement('td'); tdCount.textContent = r.count != null ? r.count : '';
        const tdTime = document.createElement('td'); tdTime.textContent = formatTime24ToAmPm(r.time || '');
        tr.appendChild(tdDate);
        tr.appendChild(tdSpecies);
        tr.appendChild(tdScientific);
        tr.appendChild(tdCount);
        tr.appendChild(tdTime);
        tbody.appendChild(tr);
    });

    // save last rows for CSV download
    window._lastReportRows = rows;
}

function downloadCSV() {
    const rows = window._lastReportRows || [];
    if (!rows || rows.length === 0) {
        alert('No report data to download');
        return;
    }
    // compute total detections from rows
    const total = rows.reduce((acc, r) => acc + (r.count || 0), 0);

    const header = ['Date','Common Name','Scientific Name','Count','Time'];
    // prepend a summary line with the total detections
    const lines = [];
    lines.push(["Total Detections", String(total)].map(v => '"' + String(v).replace(/"/g, '""') + '"').join(','));
    lines.push('');
    lines.push(header.join(','));
    rows.forEach(r => {
        const line = [
            r.date || '',
            (r.species || '').replace(/,/g, ''),
            (r.scientificName || '').replace(/,/g, ''),
            r.count != null ? r.count : '',
            formatTime24ToAmPm(r.time || '')
        ].map(v => '"' + String(v).replace(/"/g, '""') + '"').join(',');
        lines.push(line);
    });

    const csvContent = lines.join('\n');
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const ts = new Date().toISOString().slice(0,19).replace('T','_');
    a.download = `detection_report_${ts}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
}

// Export for debugging (make function global)
window.generateReport = generateReport;
window.downloadCSV = downloadCSV;

function formatTime24ToAmPm(t) {
    // t expected like 'HH:MM' or ''
    if (!t) return '';
    try {
        const parts = t.split(':');
        if (parts.length < 2) return t;
        let hh = parseInt(parts[0], 10);
        const mm = parts[1];
        const ampm = hh >= 12 ? 'PM' : 'AM';
        hh = hh % 12;
        if (hh === 0) hh = 12;
        return `${hh}:${mm} ${ampm}`;
    } catch (e) {
        return t;
    }
}
