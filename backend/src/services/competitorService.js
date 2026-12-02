import mongoose from 'mongoose';
import { Competitor } from '../models/Competitor.js';
import { AppError } from '../middleware/errorHandler.js';

function escapeRegex(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

export async function listCompetitors({ active, search, page = 1, limit = 25 }) {
  const query = {};

  if (typeof active === 'boolean') {
    query.active = active;
  }
  if (search) {
    const regex = new RegExp(escapeRegex(search.trim()), 'i');
    query.$or = [{ name: regex }, { homepage: regex }];
  }

  const skip = (page - 1) * limit;

  const [items, total] = await Promise.all([
    Competitor.find(query)
      .sort({ createdAt: -1 })
      .skip(skip)
      .limit(limit)
      .lean(),
    Competitor.countDocuments(query),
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

export async function createCompetitor({
  name,
  homepage,
  active = true,
  crawlerType = 'playwright_ui',
}) {
  const competitor = await Competitor.create({
    name: name.trim(),
    homepage: homepage.trim(),
    active,
    crawlerType,
  });
  return competitor.toObject();
}

export async function updateCompetitor(id, updates) {
  if (!mongoose.Types.ObjectId.isValid(id)) {
    throw new AppError(400, 'INVALID_IDENTIFIER', 'Invalid competitor ID.');
  }
  const cleanUpdates = {};
  if (typeof updates.active === 'boolean') cleanUpdates.active = updates.active;
  if (typeof updates.homepage === 'string') cleanUpdates.homepage = updates.homepage.trim();
  if (typeof updates.crawlerType === 'string') cleanUpdates.crawlerType = updates.crawlerType;

  const updated = await Competitor.findByIdAndUpdate(
    id,
    { $set: cleanUpdates },
    { new: true, runValidators: true }
  ).lean();

  if (!updated) {
    throw new AppError(404, 'COMPETITOR_NOT_FOUND', 'Competitor not found.');
  }
  return updated;
}
