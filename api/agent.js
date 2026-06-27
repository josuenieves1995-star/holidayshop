const { Redis } = require('@upstash/redis');
const kv = new Redis({ url: process.env.UPSTASH_REDIS_REST_URL, token: process.env.UPSTASH_REDIS_REST_TOKEN });
const { getActiveHolidays, researchProducts, applyRules } = require('../lib/research');
const { createStripeProduct } = require('../lib/stripe');

const PRODUCTS_KEY = 'hs:products';
const MAX_PRODUCTS = 40; // cap total live products

async function getExistingProducts() {
  const products = await kv.get(PRODUCTS_KEY);
  return products || [];
}

async function saveProducts(products) {
  await kv.set(PRODUCTS_KEY, products);
}

async function runAgent() {
  const results = { added: [], skipped: [], errors: [] };

  const holidays = getActiveHolidays();
  if (holidays.length === 0) {
    console.log('No active holidays in window — agent done.');
    return results;
  }

  const existing = await getExistingProducts();
  const existingTitles = existing.map(p => p.title);

  for (const holiday of holidays) {
    console.log(`Researching products for ${holiday.name}...`);

    let researched;
    try {
      researched = await researchProducts(holiday, existingTitles);
    } catch (err) {
      results.errors.push({ holiday: holiday.name, error: err.message });
      continue;
    }

    const approved = applyRules(researched);
    console.log(`${researched.length} researched → ${approved.length} passed rules`);

    for (const product of approved) {
      // Don't exceed total product cap
      if (existing.length + results.added.length >= MAX_PRODUCTS) break;

      try {
        // Create Stripe product + payment link automatically
        const stripeData = await createStripeProduct(product, holiday);

        const newProduct = {
          id: `${holiday.collection}-${Date.now()}-${Math.random().toString(36).slice(2,7)}`,
          title: product.title,
          image_url: product.image_url || null,
          cj_pid: product.cj_pid || null,
          zd_id: product.zd_id || null,
          category: product.category,
          price: product.price,
          was_price: product.was_price || null,
          margin_pct: product.margin_pct,
          ship_days: product.ship_days,
          supplier: product.supplier,
          carrier: product.carrier,
          is_preorder: product.is_preorder,
          badge: product.badge,
          ai_score: product.ai_score,
          tags: product.tags,
          cj_rating: product.cj_rating || null,
          cj_reviews: product.cj_reviews || null,
          holiday: holiday.name,
          holiday_emoji: holiday.emoji,
          holiday_collection: holiday.collection,
          stripe_payment_link: stripeData.stripe_payment_link,
          stripe_product_id: stripeData.stripe_product_id,
          created_at: new Date().toISOString()
        };

        existing.push(newProduct);
        existingTitles.push(newProduct.title);
        results.added.push(newProduct.title);

        console.log(`✓ Added: ${newProduct.title} @ $${newProduct.price} → ${newProduct.stripe_payment_link}`);

        // Respect Stripe rate limits
        await new Promise(r => setTimeout(r, 300));
      } catch (err) {
        results.errors.push({ product: product.title, error: err.message });
        console.error(`✗ Failed: ${product.title} — ${err.message}`);
      }
    }
  }

  // Remove products for holidays that have passed
  const now = new Date();
  const live = existing.filter(p => {
    const rules = require('../lib/rules.json');
    const holiday = rules.holidays.find(h => h.collection === p.holiday_collection);
    if (!holiday) return false;
    return new Date(holiday.date) > now;
  });

  await saveProducts(live);

  console.log(`Agent done. Added: ${results.added.length}, Active products: ${live.length}`);
  return results;
}

// Vercel serverless handler
module.exports = async function handler(req, res) {
  // Allow Vercel cron or requests with the agent secret
  const isCron = req.headers['x-vercel-cron'] === '1';
  const isAuthed = req.headers['authorization'] === `Bearer ${process.env.AGENT_SECRET}`;

  if (!isCron && !isAuthed) {
    return res.status(401).json({ error: 'Unauthorized' });
  }

  try {
    const results = await runAgent();
    return res.status(200).json({ ok: true, ...results });
  } catch (err) {
    console.error('Agent error:', err);
    return res.status(500).json({ error: err.message });
  }
};

module.exports.runAgent = runAgent;
