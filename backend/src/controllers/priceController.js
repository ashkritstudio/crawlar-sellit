import { listLatestPrices, listPriceHistory } from '../services/priceService.js';

export async function getPricesHandler(req, res, next) {
  try {
    const result = await listLatestPrices(req.validatedQuery || {});
    res.status(200).json({
      success: true,
      data: result,
    });
  } catch (error) {
    next(error);
  }
}

export async function getPriceHistoryHandler(req, res, next) {
  try {
    const result = await listPriceHistory(req.validatedQuery || {});
    res.status(200).json({
      success: true,
      data: result,
    });
  } catch (error) {
    next(error);
  }
}
