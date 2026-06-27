const { searchCJProducts } = require('../lib/cj');

module.exports = async function handler(req, res) {
  const secret = req.headers['authorization'];
  if (secret !== `Bearer ${process.env.AGENT_SECRET}`) {
    return res.status(401).json({ error: 'Unauthorized' });
  }

  try {
    const keyword = req.query.q || 'halloween animatronic spider';
    const results = await searchCJProducts(keyword, 5);
    return res.status(200).json({
      ok: true,
      keyword,
      count: results.length,
      sample: results.slice(0, 3).map(p => ({
        pid: p.pid,
        title: p.productNameEn,
        price: p.sellPrice,
        image: p.productImage || p.productImageSet?.split(',')[0],
        rating: p.productEvaluation,
        reviews: p.evaluateNum,
      }))
    });
  } catch (err) {
    return res.status(500).json({ error: err.message, stack: err.stack });
  }
};
