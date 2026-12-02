import { buildPricesCsvString, buildPricesExcelBuffer } from '../services/exportService.js';

export async function exportExcelHandler(req, res, next) {
  try {
    const buffer = await buildPricesExcelBuffer(req.validatedQuery || {});
    const dateStamp = new Date().toISOString().slice(0, 10);

    res.setHeader(
      'Content-Type',
      'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    );
    res.setHeader(
      'Content-Disposition',
      `attachment; filename="sellit-competitor-prices-${dateStamp}.xlsx"`
    );
    res.status(200).send(buffer);
  } catch (error) {
    next(error);
  }
}

export async function exportCsvHandler(req, res, next) {
  try {
    const csv = await buildPricesCsvString(req.validatedQuery || {});
    const dateStamp = new Date().toISOString().slice(0, 10);

    res.setHeader('Content-Type', 'text/csv; charset=utf-8');
    res.setHeader(
      'Content-Disposition',
      `attachment; filename="sellit-competitor-prices-${dateStamp}.csv"`
    );
    res.status(200).send(csv);
  } catch (error) {
    next(error);
  }
}
