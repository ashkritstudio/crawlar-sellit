import { Router } from 'express';
import { getDatabaseHealth } from '../config/db.js';
import authRoutes from './authRoutes.js';
import phoneRoutes from './phoneRoutes.js';
import competitorRoutes from './competitorRoutes.js';
import priceRoutes from './priceRoutes.js';
import crawlerRoutes from './crawlerRoutes.js';
import exportRoutes from './exportRoutes.js';
import dashboardRoutes from './dashboardRoutes.js';

const router = Router();

router.get('/health', (_req, res) => {
  const dbStatus = getDatabaseHealth();
  const isHealthy = dbStatus === 'connected';

  res.status(isHealthy ? 200 : 503).json({
    success: isHealthy,
    data: {
      status: isHealthy ? 'healthy' : 'degraded',
      database: dbStatus,
      timestamp: new Date().toISOString(),
    },
  });
});

router.use('/auth', authRoutes);
router.use('/phones', phoneRoutes);
router.use('/competitors', competitorRoutes);
router.use('/prices', priceRoutes);
router.use('/crawler', crawlerRoutes);
router.use('/export', exportRoutes);
router.use('/dashboard', dashboardRoutes);

export default router;
