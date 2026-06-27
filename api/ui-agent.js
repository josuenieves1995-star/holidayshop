const { Redis } = require('@upstash/redis');
const Anthropic = require('@anthropic-ai/sdk');

const kv = new Redis({ url: process.env.UPSTASH_REDIS_REST_URL, token: process.env.UPSTASH_REDIS_REST_TOKEN });
const client = new Anthropic({ apiKey: process.env.ANTHROPIC_API_KEY });

const UI_KEY = 'hs:ui';
const PRODUCTS_KEY = 'hs:products';

async function runUIAgent() {
  // Load current products
  const products = await kv.get(PRODUCTS_KEY) || [];

  // Get active holiday info
  const rules = require('../lib/rules.json');
  const now = new Date();
  const activeHoliday = rules.holidays
    .map(h => ({ ...h, daysUntil: Math.ceil((new Date(h.date) - now) / (1000*60*60*24)) }))
    .filter(h => h.daysUntil > 0 && h.daysUntil <= h.start_listing_days_before)
    .sort((a, b) => a.daysUntil - b.daysUntil)[0];

  if (!activeHoliday) return { ok: true, message: 'No active holiday' };

  // Pick featured products (highest margin, varied categories)
  const featured = [...products]
    .sort((a, b) => (b.margin_pct || 0) - (a.margin_pct || 0))
    .slice(0, 3)
    .map(p => p.id);

  const productSummary = products.slice(0, 10).map(p =>
    `- ${p.title} ($${p.price}, ${p.category}, ${p.badge})`
  ).join('\n');

  const prompt = `You run the UI copy for HolidayShop, a holiday dropshipping store.

Today: ${now.toDateString()}
Active holiday: ${activeHoliday.name} (${activeHoliday.daysUntil} days away)
Current products in store:
${productSummary || 'Building inventory — more products added daily'}

Write fresh, high-converting storefront UI copy. Be specific to the day count and holiday.
Keep it retail-style — fun, urgent, direct. No fluff.

Return ONLY valid JSON:
{
  "hero_headline": "3-5 word punchy headline (ALL CAPS ok)",
  "hero_subtext": "one sentence about what we sell and why buy now",
  "hero_badge": "short label for the orange badge above headline (e.g. HALLOWEEN 2026)",
  "promo_text": "full promo bar text (keep emojis, mention free shipping + days until holiday)",
  "promo_code": "discount code (keep SPOOKY26 or make seasonal variant)",
  "cta_primary": "Shop Now button text",
  "cta_secondary": "Browse All button text",
  "urgency_note": "short urgency line shown under countdown (e.g. Order by Oct 15 for guaranteed delivery)",
  "hero_emoji": "single emoji for hero section right side"
}`;

  const message = await client.messages.create({
    model: 'claude-sonnet-4-6',
    max_tokens: 512,
    messages: [{ role: 'user', content: prompt }]
  });

  const text = message.content[0].text;
  const match = text.match(/\{[\s\S]*\}/);
  if (!match) throw new Error('No JSON in UI agent response');

  const uiConfig = JSON.parse(match[0]);
  uiConfig.updated_at = new Date().toISOString();
  uiConfig.days_until = activeHoliday.daysUntil;
  uiConfig.holiday = activeHoliday.name;
  uiConfig.holiday_emoji = activeHoliday.emoji;
  uiConfig.featured_ids = featured;

  await kv.set(UI_KEY, uiConfig);
  console.log('UI config updated:', JSON.stringify(uiConfig, null, 2));
  return { ok: true, uiConfig };
}

module.exports = async function handler(req, res) {
  const isCron = req.headers['x-vercel-cron'] === '1';
  const isAuthed = req.headers['authorization'] === `Bearer ${process.env.AGENT_SECRET}`;
  if (!isCron && !isAuthed) return res.status(401).json({ error: 'Unauthorized' });

  try {
    const result = await runUIAgent();
    return res.status(200).json(result);
  } catch (err) {
    console.error('UI agent error:', err);
    return res.status(500).json({ error: err.message });
  }
};

module.exports.runUIAgent = runUIAgent;
