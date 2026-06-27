const { searchZendropProducts } = require('../lib/zendrop');

module.exports = async function handler(req, res) {
  if (req.headers['authorization'] !== `Bearer ${process.env.AGENT_SECRET}`) {
    return res.status(401).json({ error: 'Unauthorized' });
  }
  try {
    const keyword = req.query.q || '4th of july';
    const raw = await searchZendropProducts(keyword, 1, 10);
    return res.status(200).json({
      ok: true,
      keyword,
      count: Array.isArray(raw) ? raw.length : 'not array',
      raw_type: typeof raw,
      sample: Array.isArray(raw) ? raw.slice(0, 3).map(p => ({
        id: p.id,
        title: p.title || p.name,
        cost: p.variants?.[0]?.cost || p.cost || p.price,
        image: p.images?.[0]?.src || p.images?.[0] || p.image?.src || p.thumbnail,
      })) : raw,
    });
  } catch (err) {
    return res.status(500).json({ error: err.message });
  }
};
