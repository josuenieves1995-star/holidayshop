const { Redis } = require('@upstash/redis');
const Anthropic = require('@anthropic-ai/sdk');
const { getRedditToken, redditPost } = require('../lib/reddit');

const kv = new Redis({ url: process.env.UPSTASH_REDIS_REST_URL, token: process.env.UPSTASH_REDIS_REST_TOKEN });
const client = new Anthropic({ apiKey: process.env.ANTHROPIC_API_KEY });

const STORE_URL = process.env.STORE_URL || 'https://holidayshop-five.vercel.app';
const CONTENT_KEY = 'hs:marketing';

// Subreddits to rotate through — one post per day
const HALLOWEEN_SUBS = [
  'halloween', 'HalloweenDecor', 'halloweencostumes',
  'malelivingspace', 'femalelivingspace', 'HomeDecorating',
  'Frugal', 'deals', 'shutupandtakemymoney'
];

async function generateContent(products, daysUntil, holiday) {
  const topProducts = products.slice(0, 5).map(p =>
    `• ${p.title} — $${p.price}`
  ).join('\n');

  const prompt = `You run marketing for HolidayShop, a Halloween dropshipping store.

Store URL: ${STORE_URL}
Days until ${holiday}: ${daysUntil}
Top products:
${topProducts || '• Halloween accessories and decorations — new products added daily'}

Generate ALL of the following. Return ONLY valid JSON:

{
  "tiktok": {
    "hook": "first 3 seconds spoken line (must stop the scroll)",
    "script": "15-30 second TikTok script with actions in [brackets]",
    "caption": "TikTok caption under 150 chars",
    "hashtags": "#halloween #halloweendecor #spookyseason #halloweenshopping #holidayshop"
  },
  "instagram": {
    "caption": "Instagram caption 100-200 chars, punchy",
    "hashtags": "20-25 halloween hashtags",
    "story_text": "2-3 Instagram story slides — each under 8 words"
  },
  "twitter": [
    "tweet 1 under 280 chars",
    "tweet 2 under 280 chars",
    "tweet 3 under 280 chars"
  ],
  "reddit": {
    "subreddit": "halloween",
    "title": "engaging reddit post title — NOT salesy, adds value",
    "body": "2-3 paragraph helpful reddit post. Mention our store naturally at the end, not as spam. Share genuinely useful Halloween tips/ideas."
  },
  "pinterest": {
    "title": "Pinterest pin title with keywords",
    "description": "Pinterest description 200-300 chars with keywords"
  },
  "seo_tip": "one specific thing to improve on the site for SEO this week"
}`;

  const message = await client.messages.create({
    model: 'claude-sonnet-4-6',
    max_tokens: 2048,
    messages: [{ role: 'user', content: prompt }]
  });

  const text = message.content[0].text;
  const match = text.match(/\{[\s\S]*\}/);
  if (!match) throw new Error('No JSON in marketing response');
  return JSON.parse(match[0]);
}

async function postToReddit(content) {
  if (!process.env.REDDIT_CLIENT_ID) return { skipped: 'No Reddit credentials' };

  // Pick today's subreddit from rotation
  const dayOfYear = Math.floor((Date.now() - new Date(new Date().getFullYear(), 0, 0)) / 86400000);
  const subreddit = HALLOWEEN_SUBS[dayOfYear % HALLOWEEN_SUBS.length];

  const token = await getRedditToken();
  const result = await redditPost(
    token,
    subreddit,
    content.reddit.title,
    content.reddit.body + `\n\n---\n*Shop Halloween decorations at ${STORE_URL}*`
  );

  const postUrl = result?.json?.data?.url || null;
  const error = result?.json?.errors?.[0] || null;
  return { subreddit, postUrl, error };
}

async function runMarketingAgent() {
  const rules = require('../lib/rules.json');
  const now = new Date();

  const activeHoliday = rules.holidays
    .map(h => ({ ...h, daysUntil: Math.ceil((new Date(h.date) - now) / (1000*60*60*24)) }))
    .filter(h => h.daysUntil > 0 && h.daysUntil <= h.start_listing_days_before)
    .sort((a, b) => a.daysUntil - b.daysUntil)[0];

  if (!activeHoliday) return { ok: true, message: 'No active holiday' };

  const products = await kv.get('hs:products') || [];

  // Generate all content
  const content = await generateContent(products, activeHoliday.daysUntil, activeHoliday.name);

  // Post to Reddit
  let redditResult = null;
  try {
    redditResult = await postToReddit(content);
  } catch (e) {
    redditResult = { error: e.message };
  }

  // Save everything to Redis for user to access
  const saved = {
    date: now.toISOString().split('T')[0],
    holiday: activeHoliday.name,
    days_until: activeHoliday.daysUntil,
    content,
    reddit_result: redditResult,
    generated_at: now.toISOString(),
  };

  await kv.set(CONTENT_KEY, saved);

  return { ok: true, ...saved };
}

module.exports = async function handler(req, res) {
  const isCron = req.headers['x-vercel-cron'] === '1';
  const isAuthed = req.headers['authorization'] === `Bearer ${process.env.AGENT_SECRET}`;
  if (!isCron && !isAuthed) return res.status(401).json({ error: 'Unauthorized' });

  try {
    const result = await runMarketingAgent();
    return res.status(200).json(result);
  } catch (err) {
    console.error('Marketing agent error:', err);
    return res.status(500).json({ error: err.message });
  }
};

module.exports.runMarketingAgent = runMarketingAgent;
