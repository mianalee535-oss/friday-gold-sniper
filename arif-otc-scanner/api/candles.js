// ARIF OTC SCANNER — data proxy. Key user ke browser se aati hai, server par save nahi hoti.
export default async function handler(req, res) {
  const key = req.headers['x-otcfeed-key'] || '';
  const { symbol = 'EURUSD_otc', tf = '1m', limit = '120' } = req.query;
  if (!key) return res.status(401).json({ error: 'API key missing. Bot me apni OTCFeed key daalen.' });
  try {
    const url = `https://otcfeed.com/v1/candles?symbol=${encodeURIComponent(symbol)}&tf=${encodeURIComponent(tf)}&limit=${encodeURIComponent(limit)}`;
    const r = await fetch(url, { headers: { Authorization: `Bearer ${key}` } });
    const data = await r.json();
    return res.status(r.status).json(data);
  } catch (e) {
    return res.status(502).json({ error: 'OTCFeed se data nahi mila. Key aur internet check karen.' });
  }
}
