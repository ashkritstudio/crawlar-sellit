import mongoose from 'mongoose';
import { Competitor } from '../models/Competitor.js';
import { CompetitorPrice } from '../models/CompetitorPrice.js';
import { CrawlJob } from '../models/CrawlJob.js';
import { Phone } from '../models/Phone.js';
import { getNextIstScheduleTimes } from './crawlerService.js';

export async function getDashboardSummary({ competitor } = {}) {
  const priceMatch = {};
  if (competitor) {
    const comp = await Competitor.findOne({
      name: new RegExp(`^${competitor.trim().replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}$`, 'i'),
    }).lean();
    if (comp) {
      priceMatch.competitorId = comp._id;
    }
  }

  const db = mongoose.connection.db;
  const catalogueCol = db ? db.collection('catalogue') : null;

  const [
    catalogueVariantsCount,
    catalogueBrands,
    catalogueModels,
    manualPhonesCount,
    manualBrands,
    manualModels,
    statusAgg,
    latestSuccessDoc,
    latestCompletedJob,
    activeJob,
    recentJobs,
    distinctPriceBrands,
    distinctPriceStorages,
    competitors,
  ] = await Promise.all([
    catalogueCol ? catalogueCol.countDocuments({ active: { $ne: false } }) : 0,
    catalogueCol ? catalogueCol.distinct('brand', { active: { $ne: false } }) : [],
    catalogueCol
      ? catalogueCol
          .aggregate([
            { $match: { active: { $ne: false } } },
            { $group: { _id: { brand: '$brand', model: '$model' } } },
            { $count: 'count' },
          ])
          .toArray()
      : [],
    Phone.countDocuments({ active: true }),
    Phone.distinct('brand', { active: true }),
    Phone.aggregate([
      { $match: { active: true } },
      { $group: { _id: { brand: '$brand', model: '$model' } } },
      { $count: 'count' },
    ]),
    CompetitorPrice.aggregate([
      { $match: priceMatch },
      { $group: { _id: '$status', count: { $sum: 1 } } },
    ]),
    CompetitorPrice.findOne({ ...priceMatch, status: 'SUCCESS' })
      .sort({ checkedAt: -1 })
      .select('checkedAt brand model storage uptoPrice')
      .lean(),
    CrawlJob.findOne({ status: 'COMPLETED' })
      .sort({ completedAt: -1 })
      .select('competitor completedAt startedAt successful failed totalPhones')
      .lean(),
    CrawlJob.findOne({ status: { $in: ['PENDING', 'RUNNING', 'PAUSED'] } })
      .sort({ createdAt: -1 })
      .lean(),
    CrawlJob.find().sort({ createdAt: -1 }).limit(5).lean(),
    CompetitorPrice.distinct('brand', priceMatch),
    CompetitorPrice.distinct('storage', priceMatch),
    Competitor.find().sort({ name: 1 }).lean(),
  ]);

  // Combine discovered catalogue + manual phones counts cleanly
  const priceBrandsCount = distinctPriceBrands.length;
  const catalogueModelsCount = catalogueModels[0]?.count || 0;
  const manualModelsCount = manualModels[0]?.count || 0;

  const uniqueBrands = Array.from(
    new Set([...catalogueBrands, ...manualBrands, ...distinctPriceBrands].filter(Boolean))
  ).sort((a, b) => a.localeCompare(b));

  const totalBrands =
    catalogueBrands.length > 0
      ? catalogueBrands.length
      : manualBrands.length > 0
        ? manualBrands.length
        : priceBrandsCount;

  const totalModels =
    catalogueModelsCount > 0 ? catalogueModelsCount : manualModelsCount;

  const totalStorageVariants =
    catalogueVariantsCount > 0 ? catalogueVariantsCount : manualPhonesCount;

  const statusBreakdown = {
    SUCCESS: 0,
    FAILED: 0,
    UNAVAILABLE: 0,
    EXTRA_QUESTION_STOPPED: 0,
  };
  for (const row of statusAgg) {
    statusBreakdown[row._id] = row.count;
  }

  const nextScheduleRuns = getNextIstScheduleTimes(new Date(), 4);

  return {
    metrics: {
      totalBrands,
      totalModels,
      totalStorageVariants,
      successfulPrices: statusBreakdown.SUCCESS,
      failedScans: statusBreakdown.FAILED,
      unavailableScans: statusBreakdown.UNAVAILABLE,
      extraQuestionStops: statusBreakdown.EXTRA_QUESTION_STOPPED,
      lastSuccessfulScan:
        latestSuccessDoc?.checkedAt || latestCompletedJob?.completedAt || null,
      nextScheduledScan: nextScheduleRuns[0]?.ist || null,
      nextScheduledScanUtc: nextScheduleRuns[0]?.utc || null,
    },
    statusBreakdown,
    latestSuccessItem: latestSuccessDoc || null,
    latestCompletedJob: latestCompletedJob || null,
    activeJob: activeJob || null,
    recentJobs,
    schedule: {
      timezone: 'Asia/Kolkata',
      timesIst: ['09:00 AM IST', '09:00 PM IST'],
      nextRuns: nextScheduleRuns,
    },
    filters: {
      brands: uniqueBrands,
      storages: distinctPriceStorages.filter(Boolean).sort(),
      competitors: competitors.map((c) => ({
        _id: c._id,
        name: c.name,
        active: c.active,
      })),
    },
  };
}
