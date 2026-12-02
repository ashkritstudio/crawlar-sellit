import mongoose from 'mongoose';
import { Phone } from '../models/Phone.js';
import { AppError } from '../middleware/errorHandler.js';

function escapeRegex(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

export async function listPhones({
  brand,
  active,
  search,
  source = 'all',
  page = 1,
  limit = 25,
}) {
  const query = {};

  if (brand) {
    query.brand = new RegExp(`^${escapeRegex(brand.trim())}$`, 'i');
  }
  if (typeof active === 'boolean') {
    query.active = active;
  }
  if (search) {
    const regex = new RegExp(escapeRegex(search.trim()), 'i');
    query.$or = [{ brand: regex }, { model: regex }, { storage: regex }];
  }

  const skip = (page - 1) * limit;

  // Check discovered `catalogue` collection from Python crawler as well when source is 'catalogue' or 'all'
  const db = mongoose.connection.db;
  const catalogueCol = db ? db.collection('catalogue') : null;

  if (source === 'catalogue' && catalogueCol) {
    const [items, total] = await Promise.all([
      catalogueCol
        .find(query)
        .sort({ brand: 1, model: 1, storageGb: 1, storage: 1 })
        .skip(skip)
        .limit(limit)
        .toArray(),
      catalogueCol.countDocuments(query),
    ]);
    return {
      items: items.map((doc) => ({ ...doc, source: 'discovered' })),
      pagination: {
        page,
        limit,
        total,
        totalPages: Math.max(1, Math.ceil(total / limit)),
      },
    };
  }

  const [manualItems, manualTotal] = await Promise.all([
    Phone.find(query)
      .sort({ brand: 1, model: 1, storage: 1 })
      .skip(skip)
      .limit(limit)
      .lean(),
    Phone.countDocuments(query),
  ]);

  if (manualTotal > 0 || source === 'manual' || !catalogueCol) {
    return {
      items: manualItems.map((doc) => ({ ...doc, source: 'manual' })),
      pagination: {
        page,
        limit,
        total: manualTotal,
        totalPages: Math.max(1, Math.ceil(manualTotal / limit)),
      },
    };
  }

  // Fallback seamlessly to auto-discovered Cashify catalogue when `phones` has 0 rows
  const [catItems, catTotal] = await Promise.all([
    catalogueCol
      .find(query)
      .sort({ brand: 1, model: 1, storageGb: 1, storage: 1 })
      .skip(skip)
      .limit(limit)
      .toArray(),
    catalogueCol.countDocuments(query),
  ]);

  return {
    items: catItems.map((doc) => ({ ...doc, source: 'discovered' })),
    pagination: {
      page,
      limit,
      total: catTotal,
      totalPages: Math.max(1, Math.ceil(catTotal / limit)),
    },
  };
}

export async function createPhone({ brand, model, storage, active = true }) {
  const phone = await Phone.create({
    brand: brand.trim(),
    model: model.trim(),
    storage: storage.trim(),
    active,
  });
  return phone.toObject();
}

export async function updatePhoneStatus(id, { active }) {
  if (!mongoose.Types.ObjectId.isValid(id)) {
    throw new AppError(400, 'INVALID_IDENTIFIER', 'Invalid phone ID.');
  }
  const oid = new mongoose.Types.ObjectId(id);

  const phone = await Phone.findByIdAndUpdate(
    oid,
    { $set: { active } },
    { new: true }
  ).lean();
  if (phone) {
    return { ...phone, source: 'manual' };
  }

  // Also support toggling active state on discovered `catalogue` variants
  const db = mongoose.connection.db;
  if (db) {
    const res = await db.collection('catalogue').findOneAndUpdate(
      { _id: oid },
      { $set: { active } },
      { returnDocument: 'after' }
    );
    if (res) {
      return { ...res, source: 'discovered' };
    }
  }

  throw new AppError(404, 'PHONE_NOT_FOUND', 'Phone variant not found.');
}
