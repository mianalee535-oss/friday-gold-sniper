// ARIF OTC SCANNER — symbols proxy. Key user ke browser se aati hai, save nahi hoti.
export default async function handler(req, res) {
  const key = req.headers['x-otcfeed-key'] || '';
  try {
    const headers = key ? { Authorization: `Bearer ${key}` } : {};
    const r = await fetch('https://otcfeed.com/v1/symbols', { headers });
    const data = await r.json();
    return res.status(r.status).json(data);
  } catch (e) {
    return res.status(502).json({ error: 'Symbols nahi mile.' });
  }
}
