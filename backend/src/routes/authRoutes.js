import { Router } from 'express';
import { z } from 'zod';
import { loginHandler, meHandler } from '../controllers/authController.js';
import { requireAdminAuth } from '../middleware/auth.js';
import { validate } from '../middleware/validate.js';

const router = Router();

const loginSchema = z.object({
  email: z.string().trim().email('Valid email is required.'),
  password: z.string().min(1, 'Password is required.'),
});

router.post('/login', validate({ body: loginSchema }), loginHandler);
router.get('/me', requireAdminAuth, meHandler);

export default router;
