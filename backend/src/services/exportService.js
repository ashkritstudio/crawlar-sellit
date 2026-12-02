import ExcelJS from 'exceljs';
import { CompetitorPrice } from '../models/CompetitorPrice.js';
import { buildPriceQuery } from './priceService.js';

function formatIstTimestamp(dateValue) {
  if (!dateValue) return '';
  return new Intl.DateTimeFormat('en-IN', {
    timeZone: 'Asia/Kolkata',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).format(new Date(dateValue));
}

export async function fetchPricesForExport(filters) {
  const { empty, query } = await buildPriceQuery(filters);
  if (empty) return [];

  return CompetitorPrice.find(query)
    .populate('competitorId', 'name')
    .sort({ brand: 1, model: 1, storage: 1 })
    .lean();
}

export async function buildPricesExcelBuffer(filters) {
  const rows = await fetchPricesForExport(filters);

  const workbook = new ExcelJS.Workbook();
  workbook.creator = 'Sellit Competitor Price Tracker';
  workbook.created = new Date();

  const sheet = workbook.addWorksheet('Competitor Prices', {
    views: [{ state: 'frozen', ySplit: 1 }],
  });

  sheet.columns = [
    { header: 'Competitor', key: 'competitor', width: 16 },
    { header: 'Brand', key: 'brand', width: 16 },
    { header: 'Model', key: 'model', width: 28 },
    { header: 'Storage', key: 'storage', width: 14 },
    { header: 'Up To Price (INR)', key: 'uptoPrice', width: 18 },
    { header: 'Currency', key: 'currency', width: 10 },
    { header: 'Status', key: 'status', width: 26 },
    { header: 'Source URL', key: 'sourceUrl', width: 48 },
    { header: 'Checked At (IST)', key: 'checkedAtIst', width: 22 },
  ];

  const headerRow = sheet.getRow(1);
  headerRow.font = { bold: true, color: { argb: 'FFFFFFFF' } };
  headerRow.fill = {
    type: 'pattern',
    pattern: 'solid',
    fgColor: { argb: 'FF0F172A' },
  };
  headerRow.alignment = { vertical: 'middle', horizontal: 'left' };
  headerRow.height = 24;

  for (const doc of rows) {
    sheet.addRow({
      competitor: doc.competitorId?.name || 'Unknown',
      brand: doc.brand,
      model: doc.model,
      storage: doc.storage,
      uptoPrice: doc.uptoPrice ?? null,
      currency: doc.currency || 'INR',
      status: doc.status,
      sourceUrl: doc.sourceUrl || '',
      checkedAtIst: formatIstTimestamp(doc.checkedAt),
    });
  }

  sheet.getColumn('uptoPrice').numFmt = '₹#,##0';

  const buffer = await workbook.xlsx.writeBuffer();
  return Buffer.from(buffer);
}

function escapeCsvCell(value) {
  if (value === null || value === undefined) return '';
  const str = String(value);
  if (/[",\r\n]/.test(str)) {
    return `"${str.replace(/"/g, '""')}"`;
  }
  return str;
}

export async function buildPricesCsvString(filters) {
  const rows = await fetchPricesForExport(filters);
  const headers = [
    'Competitor',
    'Brand',
    'Model',
    'Storage',
    'Up To Price',
    'Currency',
    'Status',
    'Source URL',
    'Checked At (IST)',
  ];

  const lines = [headers.map(escapeCsvCell).join(',')];

  for (const doc of rows) {
    lines.push(
      [
        doc.competitorId?.name || 'Unknown',
        doc.brand,
        doc.model,
        doc.storage,
        doc.uptoPrice ?? '',
        doc.currency || 'INR',
        doc.status,
        doc.sourceUrl || '',
        formatIstTimestamp(doc.checkedAt),
      ]
        .map(escapeCsvCell)
        .join(',')
    );
  }

  return lines.join('\r\n');
}
