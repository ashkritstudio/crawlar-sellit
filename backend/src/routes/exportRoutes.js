import { Router } from 'express';
import { z } from 'zod';
import { exportCsvHandler, exportExcelHandler } from '../controllers/exportController.js';
import { PRICE_STATUSES } from '../models/CompetitorPrice.js';
import { requireAdminAuth } from '../middleware/auth.js';
import { validate } from '../middleware/validate.js';

const router = Router();

const exportQuerySchema = z.object({
  competitorId: z.string().trim().optional(),
  competitor: z.string().trim().optional(),
  brand: z.string().trim().optional(),
  brandSearch: z.string().trim().optional(),
  model: z.string().trim().optional(),
  modelSearch: z.string().trim().optional(),
  storage: z.string().trim().optional(),
  status: z.enum(PRICE_STATUSES).optional(),
  search: z.string().trim().optional(),
  from: z.string().optional(),
  to: z.string().optional(),
});

router.use(requireAdminAuth);
router.get('/excel', validate({ query: exportQuerySchema }), exportExcelHandler);
router.get('/csv', validate({ query: exportQuerySchema }), exportCsvHandler);

export default router;
