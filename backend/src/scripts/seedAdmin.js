import { env } from '../config/env.js';
import { connectDatabase, disconnectDatabase } from '../config/db.js';
import { logger } from '../config/logger.js';
import { createOrUpdateAdmin } from '../services/authService.js';
import { Competitor } from '../models/Competitor.js';

async function runSeed() {
  if (!env.ADMIN_SEED_EMAIL || !env.ADMIN_SEED_PASSWORD) {
    throw new Error(
      'ADMIN_SEED_EMAIL and ADMIN_SEED_PASSWORD must be set in backend/.env to run seed:admin.'
    );
  }

  await connectDatabase();

  const admin = await createOrUpdateAdmin({
    name: env.ADMIN_SEED_NAME,
    email: env.ADMIN_SEED_EMAIL,
    password: env.ADMIN_SEED_PASSWORD,
    role: 'superadmin',
  });

  const cashify = await Competitor.findOneAndUpdate(
    { name: 'Cashify' },
    {
      $setOnInsert: {
        name: 'Cashify',
        homepage: 'https://www.cashify.in/',
        active: true,
        crawlerType: 'playwright_ui',
      },
    },
    { upsert: true, new: true, setDefaultsOnInsert: true }
  );

  logger.info('Seed completed', {
    adminEmail: admin.email,
    competitor: cashify.name,
  });

  await disconnectDatabase();
}

runSeed().catch(async (error) => {
  logger.error('Seed failed', { message: error.message });
  await disconnectDatabase();
  process.exit(1);
});
