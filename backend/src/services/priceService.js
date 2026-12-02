import mongoose from 'mongoose';
import { Competitor } from '../models/Competitor.js';
import { CompetitorPrice } from '../models/CompetitorPrice.js';
import { PriceHistory } from '../models/PriceHistory.js';
import { AppError } from '../middleware/errorHandler.js';

function escapeRegex(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

async function resolveCompetitorFilter(competitorId, competitorName) {
  if (competitorId) {
    if (!mongoose.Types.ObjectId.isValid(competitorId)) {
      throw new AppError(400, 'INVALID_IDENTIFIER', 'Invalid competitorId.');
    }
    return new mongoose.Types.ObjectId(competitorId);
  }
  if (competitorName) {
    const comp = await Competitor.findOne({
      name: new RegExp(`^${escapeRegex(competitorName.trim())}$`, 'i'),
    }).lean();
    if (!comp) {
      return null;
    }
    return comp._id;
  }
  return undefined;
}

export async function buildPriceQuery({
  competitorId,
  competitor,
  brand,
  brandSearch,
  model,
  modelSearch,
  storage,
  status,
  search,
  from,
  to,
}) {
  const query = {};

  const resolvedCompetitorId = await resolveCompetitorFilter(competitorId, competitor);
  if (resolvedCompetitorId === null) {
    return { empty: true, query };
  }
  if (resolvedCompetitorId) {
    query.competitorId = resolvedCompetitorId;
  }

  if (brand) {
    query.brand = new RegExp(`^${escapeRegex(brand.trim())}$`, 'i');
  } else if (brandSearch) {
    query.brand = new RegExp(escapeRegex(brandSearch.trim()), 'i');
  }
  if (model) {
    query.model = new RegExp(`^${escapeRegex(model.trim())}$`, 'i');
  } else if (modelSearch) {
    query.model = new RegExp(escapeRegex(modelSearch.trim()), 'i');
  }
  if (storage) {
    query.storage = new RegExp(
      `^${escapeRegex(storage.trim()).replace(/\\s+/g, '\\s*')}$`,
      'i'
    );
  }
  if (status) {
    query.status = status;
  }
  if (from || to) {
    query.checkedAt = {};
    if (from) query.checkedAt.$gte = new Date(from);
    if (to) query.checkedAt.$lte = new Date(to);
  }
  if (search) {
    const regex = new RegExp(escapeRegex(search.trim()), 'i');
    query.$or = [{ brand: regex }, { model: regex }, { storage: regex }];
  }

  return { empty: false, query };
}

export async function listLatestPrices({
  competitorId,
  competitor,
  brand,
  brandSearch,
  model,
  modelSearch,
  storage,
  status,
  search,
  from,
  to,
  sortBy = 'checkedAt',
  sortOrder = 'desc',
  page = 1,
  limit = 25,
}) {
  const { empty, query } = await buildPriceQuery({
    competitorId,
    competitor,
    brand,
    brandSearch,
    model,
    modelSearch,
    storage,
    status,
    search,
    from,
    to,
  });

  if (empty) {
    return {
      items: [],
      pagination: { page, limit, total: 0, totalPages: 1 },
    };
  }

  const allowedSortFields = new Set(['checkedAt', 'uptoPrice', 'brand', 'model', 'status']);
  const safeSortField = allowedSortFields.has(sortBy) ? sortBy : 'checkedAt';
  const direction = sortOrder === 'asc' ? 1 : -1;
  const skip = (page - 1) * limit;

  const [items, total] = await Promise.all([
    CompetitorPrice.find(query)
      .populate('competitorId', 'name homepage active')
      .sort({ [safeSortField]: direction, _id: 1 })
      .skip(skip)
      .limit(limit)
      .lean(),
    CompetitorPrice.countDocuments(query),
  ]);

  // Attach latest previousPrice & priceDelta from PriceHistory for each row
  const historyLookups = await Promise.all(
    items.map((doc) =>
      PriceHistory.findOne({
        competitorId: doc.competitorId?._id || doc.competitorId,
        brand: doc.brand,
        model: doc.model,
        storage: doc.storage,
      })
        .sort({ checkedAt: -1, _id: -1 })
        .select('previousPrice uptoPrice checkedAt')
        .lean()
    )
  );

  return {
    items: items.map((doc, idx) => {
      const latestHist = historyLookups[idx];
      const previousPrice = latestHist?.previousPrice ?? null;
      const currentPrice = typeof doc.uptoPrice === 'number' ? doc.uptoPrice : null;
      const priceDelta =
        currentPrice !== null && previousPrice !== null
          ? currentPrice - previousPrice
          : null;
      const priceDirection =
        priceDelta === null
          ? null
          : priceDelta > 0
            ? 'UP'
            : priceDelta < 0
              ? 'DOWN'
              : 'UNCHANGED';

      return {
        ...doc,
        competitorName: doc.competitorId?.name || doc.competitor || null,
        previousPrice,
        priceDelta,
        priceDirection,
      };
    }),
    pagination: {
      page,
      limit,
      total,
      totalPages: Math.max(1, Math.ceil(total / limit)),
    },
  };
}

export async function listPriceHistory({
  competitorId,
  competitor,
  brand,
  model,
  storage,
  crawlJobId,
  from,
  to,
  page = 1,
  limit = 50,
}) {
  const query = {};

  const resolvedCompetitorId = await resolveCompetitorFilter(competitorId, competitor);
  if (resolvedCompetitorId === null) {
    return {
      items: [],
      pagination: { page, limit, total: 0, totalPages: 1 },
    };
  }
  if (resolvedCompetitorId) {
    query.competitorId = resolvedCompetitorId;
  }

  if (brand) {
    query.brand = new RegExp(`^${escapeRegex(brand.trim())}$`, 'i');
  }
  if (model) {
    query.model = new RegExp(`^${escapeRegex(model.trim())}$`, 'i');
  }
  if (storage) {
    query.storage = new RegExp(`^${escapeRegex(storage.trim())}$`, 'i');
  }
  if (crawlJobId) {
    if (!mongoose.Types.ObjectId.isValid(crawlJobId)) {
      throw new AppError(400, 'INVALID_IDENTIFIER', 'Invalid crawlJobId.');
    }
    query.crawlJobId = new mongoose.Types.ObjectId(crawlJobId);
  }
  if (from || to) {
    query.checkedAt = {};
    if (from) query.checkedAt.$gte = new Date(from);
    if (to) query.checkedAt.$lte = new Date(to);
  }

  const skip = (page - 1) * limit;

  const [items, total] = await Promise.all([
    PriceHistory.find(query)
      .populate('competitorId', 'name homepage')
      .sort({ checkedAt: -1, _id: -1 })
      .skip(skip)
      .limit(limit)
      .lean(),
    PriceHistory.countDocuments(query),
  ]);

  return {
    items: items.map((doc) => ({
      ...doc,
      competitorName: doc.competitorId?.name || null,
    })),
    pagination: {
      page,
      limit,
      total,
      totalPages: Math.max(1, Math.ceil(total / limit)),
    },
  };
}

/**
 * Safely persists a scan result into `competitor_prices` and `price_history`:
 * 1. Prevents duplicate latest-price records per (competitorId, brand, model, storage).
 * 2. Inserts a `price_history` entry ONLY when a valid price changes (or on first valid price).
 * 3. Never erases the last successful `uptoPrice` when a subsequent scan fails, is unavailable,
 *    or stops at an extra question (`EXTRA_QUESTION_STOPPED`).
 */
export async function recordScanOutcome({
  competitorId,
  brand,
  model,
  storage,
  uptoPrice = null,
  status,
  sourceUrl = null,
  checkedAt = new Date(),
  crawlJobId = null,
  errorMessage = null,
}) {
  const key = {
    competitorId,
    brand: brand.trim(),
    model: model.trim(),
    storage: storage.trim(),
  };

  const existing = await CompetitorPrice.findOne(key);

  if (status === 'SUCCESS' && typeof uptoPrice === 'number' && uptoPrice >= 0) {
    const previousPrice = existing?.uptoPrice ?? null;
    const priceChanged = previousPrice === null || previousPrice !== uptoPrice;

    if (priceChanged) {
      await PriceHistory.create({
        ...key,
        uptoPrice,
        previousPrice,
        checkedAt,
        crawlJobId,
      });
    }

    const updated = await CompetitorPrice.findOneAndUpdate(
      key,
      {
        $set: {
          ...key,
          uptoPrice,
          currency: 'INR',
          status: 'SUCCESS',
          sourceUrl,
          checkedAt,
          lastSuccessfulAt: checkedAt,
          lastError: null,
        },
      },
      { upsert: true, new: true, setDefaultsOnInsert: true }
    );

    return {
      latest: updated.toObject(),
      historyRecorded: priceChanged,
    };
  }

  // Non-SUCCESS scan (FAILED, UNAVAILABLE, EXTRA_QUESTION_STOPPED):
  // Preserve existing uptoPrice, sourceUrl (if missing), and lastSuccessfulAt.
  const preservedPrice = existing?.uptoPrice ?? null;
  const preservedSourceUrl = sourceUrl || existing?.sourceUrl || null;
  const preservedLastSuccess = existing?.lastSuccessfulAt ?? null;

  const updated = await CompetitorPrice.findOneAndUpdate(
    key,
    {
      $set: {
        ...key,
        uptoPrice: preservedPrice,
        currency: 'INR',
        status,
        sourceUrl: preservedSourceUrl,
        checkedAt,
        lastSuccessfulAt: preservedLastSuccess,
        lastError: errorMessage,
      },
    },
    { upsert: true, new: true, setDefaultsOnInsert: true }
  );

  return {
    latest: updated.toObject(),
    historyRecorded: false,
  };
}
