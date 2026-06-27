const { getActiveHolidays, researchProducts, applyRules } = require('../lib/research');

module.exports = async function handler(req, res) {
  if (req.headers['authorization'] !== `Bearer ${process.env.AGENT_SECRET}`) {
    return res.status(401).json({ error: 'Unauthorized' });
  }

  try {
    const holidays = getActiveHolidays();
    if (!holidays.length) return res.json({ ok: true, message: 'No active holidays' });

    const holiday = holidays[0];
    console.log(`Testing research for: ${holiday.name}`);

    const researched = await researchProducts(holiday, []);
    const approved = applyRules(researched);

    return res.status(200).json({
      ok: true,
      holiday: holiday.name,
      researched: researched.map(p => ({
        title: p.title,
        image_url: p.image_url,
        cost: p.cost,
        price: p.price,
        margin_pct: p.margin_pct,
        cj_pid: p.cj_pid,
      })),
      approved_count: approved.length,
      approved_titles: approved.map(p => p.title),
    });
  } catch (err) {
    return res.status(500).json({ error: err.message, stack: err.stack });
  }
};
