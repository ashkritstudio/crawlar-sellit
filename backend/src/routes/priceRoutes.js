import { Router } from 'express';
import { z } from 'zod';
import {
  getPriceHistoryHandler,
  getPricesHandler,
} from '../controllers/priceController.js';
import { PRICE_STATUSES } from '../models/CompetitorPrice.js';
import { requireAdminAuth } from '../middleware/auth.js';
import { validate } from '../middleware/validate.js';

const router = Router();

const listPricesQuerySchema = z.object({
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
  sortBy: z
    .enum(['checkedAt', 'uptoPrice', 'brand', 'model', 'status'])
    .default('checkedAt'),
  sortOrder: z.enum(['asc', 'desc']).default('desc'),
  page: z.coerce.number().int().min(1).default(1),
  limit: z.coerce.number().int().min(1).max(200).default(25),
});

const listHistoryQuerySchema = z.object({
  competitorId: z.string().trim().optional(),
  competitor: z.string().trim().optional(),
  brand: z.string().trim().optional(),
  model: z.string().trim().optional(),
  storage: z.string().trim().optional(),
  crawlJobId: z.string().trim().optional(),
  from: z.string().optional(),
  to: z.string().optional(),
  page: z.coerce.number().int().min(1).default(1),
  limit: z.coerce.number().int().min(1).max(200).default(50),
});

router.use(requireAdminAuth);
router.get('/', validate({ query: listPricesQuerySchema }), getPricesHandler);
router.get('/history', validate({ query: listHistoryQuerySchema }), getPriceHistoryHandler);

export default router;
