import { Router } from 'express';
import { z } from 'zod';
import {
  createPhoneHandler,
  getPhonesHandler,
  updatePhoneHandler,
} from '../controllers/phoneController.js';
import { requireAdminAuth } from '../middleware/auth.js';
import { validate } from '../middleware/validate.js';

const router = Router();

const listPhonesQuerySchema = z.object({
  brand: z.string().trim().min(1).optional(),
  active: z
    .enum(['true', 'false'])
    .transform((v) => v === 'true')
    .optional(),
  search: z.string().trim().min(1).optional(),
  source: z.enum(['all', 'manual', 'catalogue']).default('all'),
  page: z.coerce.number().int().min(1).default(1),
  limit: z.coerce.number().int().min(1).max(200).default(25),
});

const createPhoneBodySchema = z.object({
  brand: z.string().trim().min(1, 'Brand is required.').max(100),
  model: z.string().trim().min(1, 'Model is required.').max(150),
  storage: z.string().trim().min(1, 'Storage is required.').max(50),
  active: z.boolean().default(true),
});

const updatePhoneBodySchema = z.object({
  active: z.boolean(),
});

router.use(requireAdminAuth);
router.get('/', validate({ query: listPhonesQuerySchema }), getPhonesHandler);
router.post('/', validate({ body: createPhoneBodySchema }), createPhoneHandler);
router.patch('/:id', validate({ body: updatePhoneBodySchema }), updatePhoneHandler);

export default router;
