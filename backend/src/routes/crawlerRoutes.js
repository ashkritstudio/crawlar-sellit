import { Router } from 'express';
import { z } from 'zod';
import {
  cancelCrawlerHandler,
  getCrawlerLogsHandler,
  getCrawlerProgressHandler,
  getCrawlerStatusHandler,
  pauseCrawlerHandler,
  resumeCrawlerHandler,
  runCrawlerHandler,
} from '../controllers/crawlerController.js';
import { requireAdminAuth } from '../middleware/auth.js';
import { validate } from '../middleware/validate.js';

const router = Router();

const statusQuerySchema = z.object({
  competitor: z.string().trim().optional(),
  limit: z.coerce.number().int().min(1).max(50).default(10),
});

const progressQuerySchema = z.object({
  jobId: z.string().trim().optional(),
  competitor: z.string().trim().optional(),
});

const logsQuerySchema = z.object({
  crawlJobId: z.string().trim().optional(),
  competitor: z.string().trim().optional(),
  level: z.enum(['INFO', 'WARN', 'ERROR']).optional(),
  scanStatus: z.string().trim().optional(),
  brand: z.string().trim().optional(),
  page: z.coerce.number().int().min(1).default(1),
  limit: z.coerce.number().int().min(1).max(200).default(50),
});

const runCrawlerBodySchema = z.object({
  competitor: z.string().trim().min(1).default('Cashify'),
  brand: z.string().trim().min(1).nullable().optional(),
});

const jobControlBodySchema = z.object({
  jobId: z.string().trim().min(1).optional(),
  competitor: z.string().trim().min(1).default('Cashify'),
});

router.use(requireAdminAuth);
router.get('/status', validate({ query: statusQuerySchema }), getCrawlerStatusHandler);
router.get('/progress', validate({ query: progressQuerySchema }), getCrawlerProgressHandler);
router.get('/jobs/:jobId', getCrawlerProgressHandler);
router.get('/logs', validate({ query: logsQuerySchema }), getCrawlerLogsHandler);
router.post('/run', validate({ body: runCrawlerBodySchema }), runCrawlerHandler);
router.post('/pause', validate({ body: jobControlBodySchema }), pauseCrawlerHandler);
router.post('/resume', validate({ body: jobControlBodySchema }), resumeCrawlerHandler);
router.post('/cancel', validate({ body: jobControlBodySchema }), cancelCrawlerHandler);

export default router;
