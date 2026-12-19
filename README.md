# Client Work Manager — Skills with Hamid

## v1.2.0 mein naya kya hai

- **Shining colors:** flat black khatam — deep navy background, chamaktay
  gold/teal/violet/coral/green accent cards, premium dashboard look.
- **Calendar date picker:** jahan date likhni hai wahan 📅 button hai —
  calendar khulega, date par click karo, date khud bhar jayegi
  (Client Start Date, Week ka Kaam, Reports).
- **Week ka Kaam system:** upar poora hafta (Mon–Sun) din walay cards mein
  show hota hai. Kisi din (maslan Tuesday) par click karo, us din ki
  uploading tick karo ya dekho ke us din kya upload hua tha. Har din par
  ✓ Ho gaya / ● Kuch baqi / ○ Baqi hai bhi nazar aata hai.
  Pichla/Agla Week aur "Is Week" button bhi hai.

## v1.1.1 mein naya kya hai

- **Update download fix:** update ab `ClientWorkManager_v<version>.exe` naam
  se download hota hai. Pehle wo chalti hui app ke hi naam par save hota
  tha, jisay Windows lock kar deta tha — is liye "Update download nahi ho
  saka" aata tha. Ab ye masla khatam hai.
- Download fail ho to asal wajah screen par show hogi, aur browser se
  download karne ka option bhi milega.

## v1.1.0 mein naya kya hai

- **Naya dashboard look:** left sidebar mein Skills with Hamid ka logo,
  Dashboard / Clients / Aaj ka Kaam / Reports navigation.
- **Dashboard home:** stat cards (Total Clients, Aaj Posts, Aaj Reels,
  Ads Aaj, Is Week Posts+Reels), aaj ka pending kaam, Quick Actions.
- **Update banner:** naya version aaye to app ke upar gold banner show hoga
  "Naya version available hai" — **Update Karo** dabate hi download ho jayega.

PC app clients ka kaam manage karne ke liye: client ki details, roz ki
uploading/ad checklist, aur weekly/monthly reports. Data tumhare apne PC
par save hota hai — koi free CRM company tumhare clients tak nahi pohonchti.

## Chalana kaise hai

1. Python 3.11 ya us se naya install karo: https://www.python.org/downloads/
   (install karte waqt **"Add Python to PATH"** wala tick lazmi lagana)
2. Is folder mein **Run_ClientWorkManager.bat** par double-click karo.
3. App khul jayegi. Bas itna hi — kuch aur install nahi karna.

## Roz ka istemal (2 minute)

- **Week ka Kaam:** upar haftay ke din (Mon–Sun) cards mein hain. Din par click
  karo, har client ke samne us din ki posts aur reels ki ginti
  likho, ad chala ho to "Ad Run" tick karo, client ko report bheji ho to
  "Report Sent" tick karo, phir **Save Aaj ka Kaam** dabao.
- Purane din ka kaam dekhna ya theek karna ho to us din ke card par click
  karo, ya 📅 calendar se date select karo. Pichla/Agla Week se hafta badlo.
- **Clients tab:** naya client add karo ya list se select kar ke us ki
  details (WhatsApp, Facebook/Instagram/TikTok/YouTube links, package,
  monthly fee) bhar kar Save karo. HS Zoox pehle se add hai.

## Weekly / Monthly report

1. **Reports tab** kholo, client select karo, Weekly ya Monthly chuno,
   **Report Banao** dabao.
2. Upar totals nazar aayenge (posts, reels, ad walay din, kaam walay din)
   aur neeche din ba din list.
3. **Copy Summary** dabao — Roman Urdu summary copy ho jayegi, client ko
   WhatsApp par paste kar do.

## Update kaise hoga (auto-update)

App GitHub se khud update check karti hai, tumhein bar bar install nahi
karna padega:

1. App khulne par peeche khamoshi se check hota hai ke naya version aaya
   hai ya nahi. Khud check karna ho to upar **Check for Updates** dabao.
2. Naya version aaya ho to message show hoga: "New version available.
   Update now?" — **Yes** dabao, nayi file app ke sath wali jagah par
   download ho jayegi.
3. Phir ye app band karo aur nayi file (ClientWorkManager.exe) chala lo.
   Bas, update ho gaya.
4. **Data ka khayal:** apni **client_data.json** file nayi app ke sath
   wali jagah par rakhna, taake clients aur roz ka kaam wala data na ure.
   Agar nayi EXE usi folder mein download hui hai jahan purani app hai,
   to kuch karne ki zaroorat nahi — data wahin ka wahin rahega.

Internet na ho to update check khamoshi se skip ho jata hai, app normal
chalti rehti hai.

## Data kahan save hota hai

Sab data isi folder mein **client_data.json** file mein save hota hai.
Is file ki copy bana kar rakh lo to backup tayyar hai. App ko doosre PC
par le jana ho to poora folder copy kar do, data sath chala jayega.

## Google Sheet mein data bhejna

1. Reports tab mein **Export CSV** dabao — `exports` folder mein
   `clients.csv` aur `daily_work.csv` ban jayengi.
2. **Open Google Sheet** dabao — tumhari "Client Work Manager - Skills
   with Hamid" sheet khul jayegi.
3. Sheet mein File > Import se CSV upload kar do, ya CSV khol kar data
   copy-paste kar do.

Note: app khud Google Sheet se sync nahi karti (us ke liye Google login
permission chahiye hoti hai). Export wala tareeqa safe hai aur data tumhare
control mein rehta hai.

---
Hamid Raza (Skills with Hamid) — 03213420224
