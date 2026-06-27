const { Redis } = require('@upstash/redis');
const kv = new Redis({ url: process.env.UPSTASH_REDIS_REST_URL, token: process.env.UPSTASH_REDIS_REST_TOKEN });

// Public dashboard endpoint — shows today's generated marketing content
module.exports = async function handler(req, res) {
  if (req.headers['authorization'] !== `Bearer ${process.env.AGENT_SECRET}`) {
    return res.status(401).json({ error: 'Unauthorized' });
  }
  const content = await kv.get('hs:marketing');
  return res.status(200).json({ ok: true, content: content || null });
};
