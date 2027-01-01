# ARIF OTC SCANNER

Sirf signal/research ke liye hai. Koi auto-trading nahi, koi broker login nahi, koi order nahi.

## Vercel deploy
1. Is folder ko Vercel par import karen.
2. Framework Preset: **Other**
3. Build Command: **khaali** (koi build nahi)
4. Output Directory: khaali / root
5. Deploy karen. `index.html` top level par hai, `api/` folder data proxy ke liye hai.

## API key
OTCFeed ki key bot ke andar input field me daalen. Key sirf aap ke browser me save hoti hai, code me hardcode nahi hai.

## Warning
Ye signal guaranteed nahi hai. Pehle demo par kam se kam 100 signals log karke verify karo, phir hi live use karo. 80% payout par breakeven ke liye 55.6% win rate chahiye.
