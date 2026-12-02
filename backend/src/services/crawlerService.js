import mongoose from 'mongoose';
import { Competitor } from '../models/Competitor.js';
import { CrawlJob } from '../models/CrawlJob.js';
import { CrawlLog } from '../models/CrawlLog.js';
import { AppError } from '../middleware/errorHandler.js';

const IST_OFFSET_MS = 330 * 60 * 1000;

function escapeRegex(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

export function getNextIstScheduleTimes(now = new Date(), count = 4) {
  const istNow = new Date(now.getTime() + IST_OFFSET_MS);
  const year = istNow.getUTCFullYear();
  const month = istNow.getUTCMonth();
  const day = istNow.getUTCDate();

  const candidates = [];
  for (let dayOffset = 0; dayOffset <= 3; dayOffset += 1) {
    for (const hour of [9, 21]) {
      const utcMs = Date.UTC(year, month, day + dayOffset, hour, 0, 0, 0) - IST_OFFSET_MS;
      if (utcMs > now.getTime()) {
        const dt = new Date(utcMs);
        const istDt = new Date(utcMs + IST_OFFSET_MS);
        const pad = (n) => String(n).padStart(2, '0');
        const istIso = `${istDt.getUTCFullYear()}-${pad(istDt.getUTCMonth() + 1)}-${pad(
          istDt.getUTCDate()
        )}T${pad(istDt.getUTCHours())}:00:00+05:30`;
        candidates.push({
          ist: istIso,
          utc: dt.toISOString(),
        });
      }
    }
  }
  return candidates.slice(0, count);
}

function formatProgressSnapshot(job) {
  if (!job) return null;
  const total = job.totalPhones || 0;
  const processed =
    typeof job.processedPhones === 'number'
      ? job.processedPhones
      : (job.successful || 0) +
        (job.failed || 0) +
        (job.unavailable || 0) +
        (job.extraQuestionStopped || 0);
  const progressPercent =
    typeof job.progressPercent === 'number' && job.progressPercent > 0
      ? job.progressPercent
      : total > 0
        ? Math.min(100, Number(((processed / total) * 100).toFixed(1)))
        : 0;

  return {
    jobId: job._id,
    competitor: job.competitor,
    status: job.status,
    controlSignal: job.controlSignal || 'NONE',
    triggerType: job.triggerType,
    triggeredBy: job.triggeredBy,
    brandFilter: job.brandFilter || null,
    totalPhones: total,
    processedPhones: processed,
    remainingPhones: Math.max(0, total - processed),
    progressPercent,
    successful: job.successful || 0,
    failed: job.failed || 0,
    unavailable: job.unavailable || 0,
    extraQuestionStopped: job.extraQuestionStopped || 0,
    resumeCount: job.resumeCount || 0,
    currentItem: job.currentItem || null,
    workerId: job.workerId || null,
    heartbeatAt: job.heartbeatAt || null,
    startedAt: job.startedAt || null,
    pausedAt: job.pausedAt || null,
    resumedAt: job.resumedAt || null,
    cancelledAt: job.cancelledAt || null,
    completedAt: job.completedAt || null,
    errorMessage: job.errorMessage || null,
    createdAt: job.createdAt,
  };
}

export async function getCrawlerStatus({ competitor, limit = 10 }) {
  const jobFilter = {};
  if (competitor) {
    jobFilter.competitor = new RegExp(`^${escapeRegex(competitor.trim())}$`, 'i');
  }

  const [activeJob, recentJobs, statusCounts] = await Promise.all([
    CrawlJob.findOne({
      ...jobFilter,
      status: { $in: ['PENDING', 'RUNNING', 'PAUSED'] },
    })
      .sort({ createdAt: -1 })
      .lean(),
    CrawlJob.find(jobFilter)
      .sort({ createdAt: -1, startedAt: -1 })
      .limit(limit)
      .lean(),
    CrawlJob.aggregate([
      { $match: jobFilter },
      { $group: { _id: '$status', count: { $sum: 1 } } },
    ]),
  ]);

  const countsByStatus = {};
  for (const row of statusCounts) {
    countsByStatus[row._id] = row.count;
  }

  return {
    isRunning: Boolean(activeJob && ['PENDING', 'RUNNING'].includes(activeJob.status)),
    isPaused: Boolean(activeJob && activeJob.status === 'PAUSED'),
    activeJob,
    activeProgress: formatProgressSnapshot(activeJob),
    recentJobs,
    countsByStatus,
    schedule: {
      timezone: 'Asia/Kolkata',
      timesIst: ['09:00 AM IST', '09:00 PM IST'],
      nextRuns: getNextIstScheduleTimes(new Date(), 4),
    },
  };
}

export async function getCrawlerProgress({ jobId, competitor }) {
  let job = null;
  if (jobId) {
    if (!mongoose.Types.ObjectId.isValid(jobId)) {
      throw new AppError(400, 'INVALID_IDENTIFIER', 'Invalid crawl jobId.');
    }
    job = await CrawlJob.findById(jobId).lean();
    if (!job) {
      throw new AppError(404, 'CRAWL_JOB_NOT_FOUND', 'Crawl job not found.');
    }
  } else {
    const filter = {};
    if (competitor) {
      filter.competitor = new RegExp(`^${escapeRegex(competitor.trim())}$`, 'i');
    }
    job = await CrawlJob.findOne(filter).sort({ createdAt: -1 }).lean();
  }

  return {
    progress: formatProgressSnapshot(job),
    job,
  };
}

export async function getCrawlerLogs({
  crawlJobId,
  competitor,
  level,
  scanStatus,
  brand,
  page = 1,
  limit = 50,
}) {
  const query = {};

  if (crawlJobId) {
    if (!mongoose.Types.ObjectId.isValid(crawlJobId)) {
      throw new AppError(400, 'INVALID_IDENTIFIER', 'Invalid crawlJobId.');
    }
    query.crawlJobId = new mongoose.Types.ObjectId(crawlJobId);
  }
  if (competitor) {
    query.competitor = new RegExp(`^${escapeRegex(competitor.trim())}$`, 'i');
  }
  if (level) {
    query.level = level;
  }
  if (scanStatus) {
    query.scanStatus = scanStatus;
  }
  if (brand) {
    query.brand = new RegExp(`^${escapeRegex(brand.trim())}$`, 'i');
  }

  const skip = (page - 1) * limit;

  const [items, total] = await Promise.all([
    CrawlLog.find(query)
      .sort({ createdAt: -1, _id: -1 })
      .skip(skip)
      .limit(limit)
      .lean(),
    CrawlLog.countDocuments(query),
  ]);

  return {
    items,
    pagination: {
      page,
      limit,
      total,
      totalPages: Math.max(1, Math.ceil(total / limit)),
    },
  };
}

export async function triggerManualCrawl({
  competitor = 'Cashify',
  brand = null,
  adminEmail,
}) {
  const compDoc = await Competitor.findOne({
    name: new RegExp(`^${escapeRegex(competitor.trim())}$`, 'i'),
  }).lean();

  if (!compDoc) {
    throw new AppError(
      404,
      'COMPETITOR_NOT_FOUND',
      `Competitor "${competitor}" is not registered in competitors collection.`
    );
  }

  if (!compDoc.active) {
    throw new AppError(
      400,
      'COMPETITOR_INACTIVE',
      `Competitor "${compDoc.name}" is currently inactive.`
    );
  }

  const existingActive = await CrawlJob.findOne({
    competitor: compDoc.name,
    status: { $in: ['PENDING', 'RUNNING', 'PAUSED'] },
  }).lean();

  if (existingActive) {
    throw new AppError(
      409,
      'CRAWL_ALREADY_ACTIVE',
      `A crawl job (${existingActive.status}) is already active or paused for ${compDoc.name}.`,
      { activeJobId: existingActive._id, activeStatus: existingActive.status }
    );
  }

  const job = await CrawlJob.create({
    competitor: compDoc.name,
    competitorId: compDoc._id,
    status: 'PENDING',
    controlSignal: 'NONE',
    brandFilter: brand ? brand.trim() : null,
    triggerType: 'MANUAL',
    triggeredBy: adminEmail || 'admin',
  });

  await CrawlLog.create({
    crawlJobId: job._id,
    competitor: compDoc.name,
    level: 'INFO',
    message: `Manual crawl job queued by ${adminEmail || 'admin'}.`,
    metadata: { triggerType: 'MANUAL', brandFilter: brand ? brand.trim() : null },
  });

  return job.toObject();
}

async function resolveTargetJob({ jobId, competitor, allowedStatuses }) {
  const filter = { status: { $in: allowedStatuses } };
  if (jobId) {
    if (!mongoose.Types.ObjectId.isValid(jobId)) {
      throw new AppError(400, 'INVALID_IDENTIFIER', 'Invalid crawl jobId.');
    }
    filter._id = new mongoose.Types.ObjectId(jobId);
  } else if (competitor) {
    filter.competitor = new RegExp(`^${escapeRegex(competitor.trim())}$`, 'i');
  }

  const job = await CrawlJob.findOne(filter).sort({ createdAt: -1 });
  return job;
}

export async function pauseCrawlJob({ jobId, competitor, adminEmail }) {
  const job = await resolveTargetJob({
    jobId,
    competitor,
    allowedStatuses: ['PENDING', 'RUNNING'],
  });
  if (!job) {
    throw new AppError(
      404,
      'NO_PAUSABLE_JOB',
      'No pending or running crawl job found to pause.'
    );
  }

  if (job.status === 'PENDING') {
    job.status = 'PAUSED';
    job.pausedAt = new Date();
    job.controlSignal = 'NONE';
  } else {
    job.controlSignal = 'PAUSE';
  }
  await job.save();

  await CrawlLog.create({
    crawlJobId: job._id,
    competitor: job.competitor,
    level: 'INFO',
    message: `Pause requested by ${adminEmail || 'admin'}.`,
    metadata: { previousStatus: job.status },
  });

  return job.toObject();
}

export async function resumeCrawlJob({ jobId, competitor, adminEmail }) {
  const job = await resolveTargetJob({
    jobId,
    competitor,
    allowedStatuses: ['PAUSED'],
  });
  if (!job) {
    throw new AppError(
      404,
      'NO_PAUSED_JOB',
      'No paused crawl job found to resume.'
    );
  }

  job.controlSignal = 'RESUME';
  await job.save();

  await CrawlLog.create({
    crawlJobId: job._id,
    competitor: job.competitor,
    level: 'INFO',
    message: `Resume requested by ${adminEmail || 'admin'}. Worker will continue from checkpoint.`,
  });

  return job.toObject();
}

export async function cancelCrawlJob({ jobId, competitor, adminEmail }) {
  const job = await resolveTargetJob({
    jobId,
    competitor,
    allowedStatuses: ['PENDING', 'RUNNING', 'PAUSED'],
  });
  if (!job) {
    throw new AppError(
      404,
      'NO_CANCELLABLE_JOB',
      'No active or paused crawl job found to cancel.'
    );
  }

  const now = new Date();
  if (job.status === 'PENDING' || job.status === 'PAUSED') {
    job.status = 'CANCELLED';
    job.controlSignal = 'NONE';
    job.cancelledAt = now;
    job.completedAt = now;
    job.currentItem = null;
  } else {
    job.controlSignal = 'CANCEL';
  }
  await job.save();

  await CrawlLog.create({
    crawlJobId: job._id,
    competitor: job.competitor,
    level: 'WARN',
    message: `Safe cancellation requested by ${adminEmail || 'admin'}.`,
  });

  return job.toObject();
}
