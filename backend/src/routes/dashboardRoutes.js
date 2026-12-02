import { Router } from 'express';
import { getDashboardSummaryHandler } from '../controllers/dashboardController.js';
import { requireAdminAuth } from '../middleware/auth.js';

const router = Router();

router.use(requireAdminAuth);
router.get('/summary', getDashboardSummaryHandler);

export default router;
