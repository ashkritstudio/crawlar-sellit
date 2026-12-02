import { after, before, describe, it } from 'node:test';
import assert from 'node:assert/strict';
import request from 'supertest';
import ExcelJS from 'exceljs';
import { MongoMemoryServer } from 'mongodb-memory-server';

process.env.NODE_ENV = 'test';
process.env.JWT_SECRET = 'integration_test_jwt_secret_key_12345';

const { connectDatabase, disconnectDatabase } = await import('../config/db.js');
const { createApp } = await import('../app.js');
const { createOrUpdateAdmin } = await import('../services/authService.js');
const { recordScanOutcome } = await import('../services/priceService.js');
const { CompetitorPrice } = await import('../models/CompetitorPrice.js');
const { PriceHistory } = await import('../models/PriceHistory.js');
const { CrawlJob } = await import('../models/CrawlJob.js');
const { CrawlLog } = await import('../models/CrawlLog.js');

describe('Sellit Backend API & MongoDB Integration Tests', () => {
  let mongod;
  let app;
  let adminToken;
  let cashifyId;

  before(async () => {
    mongod = await MongoMemoryServer.create();
    await connectDatabase(mongod.getUri(), 'sellit_price_tracker_test');
    app = createApp();

    await createOrUpdateAdmin({
      name: 'Test Admin',
      email: 'admin@sellit.co.in',
      password: 'StrongPassword123!',
      role: 'superadmin',
    });
  });

  after(async () => {
    await disconnectDatabase();
    if (mongod) {
      await mongod.stop();
    }
  });

  it('GET /api/health returns connected database state', async () => {
    const res = await request(app).get('/api/health');
    assert.equal(res.status, 200);
    assert.equal(res.body.success, true);
    assert.equal(res.body.data.database, 'connected');
  });

  it('blocks unauthenticated access to protected routes', async () => {
    const res = await request(app).get('/api/phones');
    assert.equal(res.status, 401);
    assert.equal(res.body.success, false);
  });

  it('authenticates admin user and returns JWT + profile', async () => {
    const badLogin = await request(app).post('/api/auth/login').send({
      email: 'admin@sellit.co.in',
      password: 'WrongPassword',
    });
    assert.equal(badLogin.status, 401);

    const loginRes = await request(app).post('/api/auth/login').send({
      email: 'admin@sellit.co.in',
      password: 'StrongPassword123!',
    });
    assert.equal(loginRes.status, 200);
    assert.ok(loginRes.body.data.token);
    adminToken = loginRes.body.data.token;

    const meRes = await request(app)
      .get('/api/auth/me')
      .set('Authorization', `Bearer ${adminToken}`);
    assert.equal(meRes.status, 200);
    assert.equal(meRes.body.data.user.email, 'admin@sellit.co.in');
  });

  it('creates, validates, prevents duplicates, and paginates phones', async () => {
    const invalid = await request(app)
      .post('/api/phones')
      .set('Authorization', `Bearer ${adminToken}`)
      .send({ brand: '', model: 'iPhone 14', storage: '128 GB' });
    assert.equal(invalid.status, 400);

    const created = await request(app)
      .post('/api/phones')
      .set('Authorization', `Bearer ${adminToken}`)
      .send({ brand: 'Apple', model: 'iPhone 14', storage: '128 GB' });
    assert.equal(created.status, 201);

    const duplicate = await request(app)
      .post('/api/phones')
      .set('Authorization', `Bearer ${adminToken}`)
      .send({ brand: 'Apple', model: 'iPhone 14', storage: '128 GB' });
    assert.equal(duplicate.status, 409);

    await request(app)
      .post('/api/phones')
      .set('Authorization', `Bearer ${adminToken}`)
      .send({ brand: 'Samsung', model: 'Galaxy S23', storage: '256 GB' });

    const listRes = await request(app)
      .get('/api/phones?brand=Apple&page=1&limit=10')
      .set('Authorization', `Bearer ${adminToken}`);
    assert.equal(listRes.status, 200);
    assert.equal(listRes.body.data.items.length, 1);
    assert.equal(listRes.body.data.pagination.total, 1);
  });

  it('creates, validates, prevents duplicates, and lists competitors', async () => {
    const badUrl = await request(app)
      .post('/api/competitors')
      .set('Authorization', `Bearer ${adminToken}`)
      .send({ name: 'Cashify', homepage: 'not-a-url' });
    assert.equal(badUrl.status, 400);

    const created = await request(app)
      .post('/api/competitors')
      .set('Authorization', `Bearer ${adminToken}`)
      .send({
        name: 'Cashify',
        homepage: 'https://www.cashify.in/',
        active: true,
        crawlerType: 'playwright_ui',
      });
    assert.equal(created.status, 201);
    cashifyId = created.body.data._id;

    const duplicate = await request(app)
      .post('/api/competitors')
      .set('Authorization', `Bearer ${adminToken}`)
      .send({
        name: 'Cashify',
        homepage: 'https://www.cashify.in/',
      });
    assert.equal(duplicate.status, 409);

    const listRes = await request(app)
      .get('/api/competitors')
      .set('Authorization', `Bearer ${adminToken}`);
    assert.equal(listRes.status, 200);
    assert.equal(listRes.body.data.items.length, 1);
  });

  it('prevents duplicate latest prices, logs history on price change, and preserves last price on failed scan', async () => {
    const t1 = new Date('2026-11-27T03:30:00.000Z');
    const first = await recordScanOutcome({
      competitorId: cashifyId,
      brand: 'Apple',
      model: 'iPhone 14',
      storage: '128 GB',
      uptoPrice: 32500,
      status: 'SUCCESS',
      sourceUrl: 'https://www.cashify.in/sell-old-mobile-phones/used-apple-iphone-14',
      checkedAt: t1,
    });
    assert.equal(first.historyRecorded, true);

    // Same price again -> no duplicate latest record, no redundant history entry
    const t2 = new Date('2026-11-27T09:00:00.000Z');
    const unchanged = await recordScanOutcome({
      competitorId: cashifyId,
      brand: 'Apple',
      model: 'iPhone 14',
      storage: '128 GB',
      uptoPrice: 32500,
      status: 'SUCCESS',
      sourceUrl: 'https://www.cashify.in/sell-old-mobile-phones/used-apple-iphone-14',
      checkedAt: t2,
    });
    assert.equal(unchanged.historyRecorded, false);

    // Price drops -> history recorded with previousPrice = 32500
    const t3 = new Date('2026-11-27T15:30:00.000Z');
    const changed = await recordScanOutcome({
      competitorId: cashifyId,
      brand: 'Apple',
      model: 'iPhone 14',
      storage: '128 GB',
      uptoPrice: 31800,
      status: 'SUCCESS',
      sourceUrl: 'https://www.cashify.in/sell-old-mobile-phones/used-apple-iphone-14',
      checkedAt: t3,
    });
    assert.equal(changed.historyRecorded, true);

    // Subsequent EXTRA_QUESTION_STOPPED / FAILED scan -> MUST preserve uptoPrice = 31800!
    const t4 = new Date('2026-11-28T03:30:00.000Z');
    const failedScan = await recordScanOutcome({
      competitorId: cashifyId,
      brand: 'Apple',
      model: 'iPhone 14',
      storage: '128 GB',
      uptoPrice: null,
      status: 'EXTRA_QUESTION_STOPPED',
      checkedAt: t4,
      errorMessage: 'Condition question encountered after storage selection.',
    });
    assert.equal(failedScan.historyRecorded, false);
    assert.equal(failedScan.latest.uptoPrice, 31800);
    assert.equal(failedScan.latest.status, 'EXTRA_QUESTION_STOPPED');

    // Enforce DB-level uniqueness check
    const countLatest = await CompetitorPrice.countDocuments({
      competitorId: cashifyId,
      brand: 'Apple',
      model: 'iPhone 14',
      storage: '128 GB',
    });
    assert.equal(countLatest, 1);

    const historyCount = await PriceHistory.countDocuments({
      competitorId: cashifyId,
      brand: 'Apple',
      model: 'iPhone 14',
      storage: '128 GB',
    });
    assert.equal(historyCount, 2);

    const pricesRes = await request(app)
      .get('/api/prices?competitor=Cashify&brand=Apple')
      .set('Authorization', `Bearer ${adminToken}`);
    assert.equal(pricesRes.status, 200);
    assert.equal(pricesRes.body.data.items.length, 1);
    assert.equal(pricesRes.body.data.items[0].uptoPrice, 31800);
    assert.equal(pricesRes.body.data.items[0].previousPrice, 32500);
    assert.equal(pricesRes.body.data.items[0].priceDelta, -700);
    assert.equal(pricesRes.body.data.items[0].priceDirection, 'DOWN');

    const summaryRes = await request(app)
      .get('/api/dashboard/summary')
      .set('Authorization', `Bearer ${adminToken}`);
    assert.equal(summaryRes.status, 200);
    assert.equal(summaryRes.body.data.metrics.extraQuestionStops, 1);
    assert.equal(summaryRes.body.data.schedule.timezone, 'Asia/Kolkata');

    const historyRes = await request(app)
      .get('/api/prices/history?brand=Apple&model=iPhone%2014')
      .set('Authorization', `Bearer ${adminToken}`);
    assert.equal(historyRes.status, 200);
    assert.equal(historyRes.body.data.items.length, 2);
    assert.equal(historyRes.body.data.items[0].uptoPrice, 31800);
    assert.equal(historyRes.body.data.items[0].previousPrice, 32500);
  });

  it('queues manual crawl jobs, prevents overlapping triggers, and exposes status & logs', async () => {
    const triggerRes = await request(app)
      .post('/api/crawler/run')
      .set('Authorization', `Bearer ${adminToken}`)
      .send({ competitor: 'Cashify' });
    assert.equal(triggerRes.status, 202);
    assert.equal(triggerRes.body.data.status, 'PENDING');
    const jobId = triggerRes.body.data._id;

    // Duplicate concurrent run rejected with 409
    const conflictRes = await request(app)
      .post('/api/crawler/run')
      .set('Authorization', `Bearer ${adminToken}`)
      .send({ competitor: 'Cashify' });
    assert.equal(conflictRes.status, 409);

    const statusRes = await request(app)
      .get('/api/crawler/status?competitor=Cashify')
      .set('Authorization', `Bearer ${adminToken}`);
    assert.equal(statusRes.status, 200);
    assert.equal(statusRes.body.data.isRunning, true);
    assert.equal(statusRes.body.data.activeJob._id, jobId);
    assert.equal(statusRes.body.data.schedule.timezone, 'Asia/Kolkata');
    assert.equal(statusRes.body.data.schedule.nextRuns.length, 4);

    const progressRes = await request(app)
      .get(`/api/crawler/jobs/${jobId}`)
      .set('Authorization', `Bearer ${adminToken}`);
    assert.equal(progressRes.status, 200);
    assert.equal(progressRes.body.data.progress.jobId, jobId);
    assert.equal(progressRes.body.data.progress.status, 'PENDING');

    // Pause -> Resume -> Cancel lifecycle on the queued job
    const pauseRes = await request(app)
      .post('/api/crawler/pause')
      .set('Authorization', `Bearer ${adminToken}`)
      .send({ jobId, competitor: 'Cashify' });
    assert.equal(pauseRes.status, 200);
    assert.equal(pauseRes.body.data.status, 'PAUSED');

    const resumeRes = await request(app)
      .post('/api/crawler/resume')
      .set('Authorization', `Bearer ${adminToken}`)
      .send({ jobId, competitor: 'Cashify' });
    assert.equal(resumeRes.status, 200);
    assert.equal(resumeRes.body.data.controlSignal, 'RESUME');

    const cancelRes = await request(app)
      .post('/api/crawler/cancel')
      .set('Authorization', `Bearer ${adminToken}`)
      .send({ jobId, competitor: 'Cashify' });
    assert.equal(cancelRes.status, 200);
    assert.equal(cancelRes.body.data.status, 'CANCELLED');

    const logsRes = await request(app)
      .get(`/api/crawler/logs?crawlJobId=${jobId}`)
      .set('Authorization', `Bearer ${adminToken}`);
    assert.equal(logsRes.status, 200);
    assert.ok(logsRes.body.data.items.length >= 4);

    // Verify CrawlJob & CrawlLog models exist cleanly
    const jobCount = await CrawlJob.countDocuments();
    const logCount = await CrawlLog.countDocuments();
    assert.equal(jobCount, 1);
    assert.ok(logCount >= 4);
  });

  it('exports Excel (.xlsx) and CSV files', async () => {
    const excelRes = await request(app)
      .get('/api/export/excel')
      .set('Authorization', `Bearer ${adminToken}`)
      .buffer(true)
      .parse((res, callback) => {
        const chunks = [];
        res.on('data', (chunk) => chunks.push(chunk));
        res.on('end', () => callback(null, Buffer.concat(chunks)));
      });

    assert.equal(excelRes.status, 200);
    assert.match(
      excelRes.headers['content-type'],
      /application\/vnd\.openxmlformats-officedocument\.spreadsheetml\.sheet/
    );

    const wb = new ExcelJS.Workbook();
    await wb.xlsx.load(excelRes.body);
    const sheet = wb.getWorksheet('Competitor Prices');
    assert.ok(sheet);
    assert.equal(sheet.getRow(2).getCell(2).value, 'Apple');
    assert.equal(sheet.getRow(2).getCell(5).value, 31800);

    const csvRes = await request(app)
      .get('/api/export/csv')
      .set('Authorization', `Bearer ${adminToken}`);
    assert.equal(csvRes.status, 200);
    assert.match(csvRes.text, /Cashify,Apple,iPhone 14,128 GB,31800,INR/);
  });
});
