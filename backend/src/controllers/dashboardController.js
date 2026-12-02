import { getDashboardSummary } from '../services/dashboardService.js';

export async function getDashboardSummaryHandler(req, res, next) {
  try {
    const data = await getDashboardSummary({
      competitor: req.query?.competitor,
    });
    res.status(200).json({
      success: true,
      data,
    });
  } catch (error) {
    next(error);
  }
}
