import { Router } from 'express';
import { z } from 'zod';
import {
  createCompetitorHandler,
  getCompetitorsHandler,
  updateCompetitorHandler,
} from '../controllers/competitorController.js';
import { requireAdminAuth } from '../middleware/auth.js';
import { validate } from '../middleware/validate.js';

const router = Router();

const listCompetitorsQuerySchema = z.object({
  active: z
    .enum(['true', 'false'])
    .transform((v) => v === 'true')
    .optional(),
  search: z.string().trim().min(1).optional(),
  page: z.coerce.number().int().min(1).default(1),
  limit: z.coerce.number().int().min(1).max(200).default(25),
});

const createCompetitorBodySchema = z.object({
  name: z.string().trim().min(1, 'Competitor name is required.').max(100),
  homepage: z
    .string()
    .trim()
    .url('Homepage must be a valid URL including http:// or https://'),
  active: z.boolean().default(true),
  crawlerType: z.enum(['playwright_ui', 'api', 'manual']).default('playwright_ui'),
});

const updateCompetitorBodySchema = z.object({
  active: z.boolean().optional(),
  homepage: z
    .string()
    .trim()
    .url('Homepage must be a valid URL including http:// or https://')
    .optional(),
  crawlerType: z.enum(['playwright_ui', 'api', 'manual']).optional(),
});

router.use(requireAdminAuth);
router.get('/', validate({ query: listCompetitorsQuerySchema }), getCompetitorsHandler);
router.post('/', validate({ body: createCompetitorBodySchema }), createCompetitorHandler);
router.patch('/:id', validate({ body: updateCompetitorBodySchema }), updateCompetitorHandler);

export default router;
