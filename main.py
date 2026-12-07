import os, asyncio, re
from psycopg_pool import ConnectionPool
from psycopg.rows import dict_row
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from aiogram.filters import CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from apscheduler.schedulers.asyncio import AsyncIOScheduler

TZ=ZoneInfo('Asia/Tashkent')
ADMIN=int(os.environ['ADMIN_ID']); bot=Bot(os.environ['BOT_TOKEN']); dp=Dispatcher()
# PostgreSQL connection (Railway DATABASE_URL)
DATABASE_URL = os.environ['DATABASE_URL']
pool = ConnectionPool(conninfo=DATABASE_URL, min_size=1, max_size=5,
                      kwargs={'row_factory': dict_row}, open=True)
stores=['ELtro','Vibron','710 Market']

class QueryResult:
 def __init__(self, rows): self.rows=rows
 def fetchone(self): return self.rows[0] if self.rows else None
 def fetchall(self): return self.rows

def sql(q,*a):
 # Current bot uses ? placeholders; psycopg uses %s.
 q=q.replace('?', '%s')
 with pool.connection() as conn:
  with conn.cursor() as cur:
   cur.execute(q,a)
   result=cur.fetchall() if cur.description else []
 return QueryResult(result)

def now(): return datetime.now(TZ).isoformat(timespec='seconds')

# Create tables once on startup. PostgreSQL SERIAL generates product/ticket IDs.
SCHEMA = [
 '''CREATE TABLE IF NOT EXISTS products (
      id BIGSERIAL PRIMARY KEY, store TEXT, uz TEXT, ru TEXT,
      amount INTEGER, active INTEGER DEFAULT 1)''',
 '''CREATE TABLE IF NOT EXISTS users (id BIGINT PRIMARY KEY, lang TEXT)''',
 '''CREATE TABLE IF NOT EXISTS tickets (
      id BIGSERIAL PRIMARY KEY, uid BIGINT, kind TEXT, store TEXT,
      product TEXT, amount INTEGER, status TEXT, detail TEXT, media TEXT,
      card TEXT, owner TEXT, created TEXT, paid_at TEXT, username TEXT)''',
 '''CREATE TABLE IF NOT EXISTS history (
      id BIGSERIAL PRIMARY KEY, ticket BIGINT, sender TEXT, body TEXT,
      media TEXT, created TEXT)''',
 '''CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)''',
 '''CREATE TABLE IF NOT EXISTS response_templates (id BIGSERIAL PRIMARY KEY, store TEXT, title TEXT NOT NULL, uz TEXT NOT NULL, ru TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1)''',
 '''CREATE TABLE IF NOT EXISTS automatic_replies (code TEXT PRIMARY KEY, title TEXT NOT NULL, uz TEXT NOT NULL, ru TEXT NOT NULL)''',
 '''CREATE INDEX IF NOT EXISTS tickets_paid_report_idx
      ON tickets (status, paid_at, store)''',
 '''CREATE INDEX IF NOT EXISTS tickets_owner_idx ON tickets (uid, id)'''
]
for statement in SCHEMA: sql(statement)
seed=[[(10000,['Saiy Pods Pro 3','Power Bank','Clip-210','Smart Watch','Smart Braslet','3-pin iPhone zaryadchik']),(5000,['2-pin 20W iPhone zaryadchik','2-pin 35W iPhone zaryadchik'])],[(10000,['Power Bank','AirPods 4','Smart Watch X Series']),(5000,['7+1 Smart Watch','Pro 2','Pods 3','Pods 4']),(3000,['Samsung zaryadchik','iPhone golovka'])],[(10000,['Smart Watch X Series','2-pin 25W iPhone zaryadchik']),(5000,['Samsung 65W zaryadchik','iPhone Type-C kabel','Pro 2'])]]
if not sql("SELECT 1 FROM meta WHERE k='seed'").fetchone():
 for store,groups in zip(stores,seed):
  for amount,names in groups:
   for name in names:
    ru=name.replace('zaryadchik','зарядное устройство').replace('golovka','адаптер').replace('kabel','кабель').replace('Smart Braslet','Смарт-браслет')
    sql('INSERT INTO products(store,uz,ru,amount) VALUES(?,?,?,?)',store,name,ru,amount)
 sql("INSERT INTO meta(k,v) VALUES('seed','1') ON CONFLICT (k) DO NOTHING")
def lang(uid):
 r=sql('SELECT lang FROM users WHERE id=?',uid).fetchone(); return r['lang'] if r else 'uz'
def tr(uid,u,r): return r if lang(uid)=='ru' else u
def kb(items): return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=t,callback_data=d)] for t,d in items])
def reply(items): return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=t)] for t in items],resize_keyboard=True,is_persistent=True)
ADMIN_MENU=['💰 Cashback arizalari','📩 Shikoyatlar','📦 Mahsulotlarni boshqarish','📊 Cashback hisoboti','📋 Shablon javoblar']
class Flow(StatesGroup):
 review=State(); card=State(); owner=State(); detail=State(); negative=State(); evidence=State(); edit=State(); dates=State(); message=State(); template_edit=State(); auto_edit=State(); reject=State()
async def menu(m):
 uid=m.from_user.id
 await m.answer(tr(uid,'Menyuni tanlang','Выберите меню'),reply_markup=reply(ADMIN_MENU if uid==ADMIN else [tr(uid,'🎁 Cashback olish','🎁 Получить кешбэк'),tr(uid,'📝 Shikoyat qoldirish','📝 Жалоба'),tr(uid,'📋 Mening arizalarim','📋 Мои заявки'),'🌐 Til / Язык']))
@dp.message(F.text=='/cancel')
async def cancel_step(m:Message,state:FSMContext):
 await state.clear(); await m.answer('Bekor qilindi' if m.from_user.id==ADMIN else tr(m.from_user.id,'Bekor qilindi','Отменено'))

@dp.message(CommandStart())
async def start(m:Message,state:FSMContext):
 await state.clear()
 if m.from_user.id==ADMIN: await menu(m)
 else: await m.answer('Til / Язык',reply_markup=kb([('O‘zbekcha','lang:uz'),('Русский','lang:ru')]))
@dp.callback_query(F.data.startswith('lang:'))
async def language(c:CallbackQuery):
 sql('INSERT INTO users(id,lang) VALUES(?,?) ON CONFLICT (id) DO UPDATE SET lang=EXCLUDED.lang',c.from_user.id,c.data.split(':')[1]); await c.answer(); await c.message.answer(tr(c.from_user.id,'Menyu','Меню'),reply_markup=reply([tr(c.from_user.id,'🎁 Cashback olish','🎁 Получить кешбэк'),tr(c.from_user.id,'📝 Shikoyat qoldirish','📝 Жалоба'),tr(c.from_user.id,'📋 Mening arizalarim','📋 Мои заявки'),'🌐 Til / Язык']))
@dp.message(F.text.in_(['🎁 Cashback olish','🎁 Получить кешбэк','📝 Shikoyat qoldirish','📝 Жалоба']))
async def choose(m:Message,state:FSMContext):
 await state.clear(); kind='cash' if m.text.startswith('🎁') else 'complaint'; await state.update_data(kind=kind)
 await m.answer(tr(m.from_user.id,'Do‘konni tanlang','Выберите магазин'),reply_markup=kb([(s,f'store:{i}:{kind}') for i,s in enumerate(stores)]))
@dp.callback_query(F.data.startswith('store:'))
async def store(c:CallbackQuery,state:FSMContext):
 _,i,kind=c.data.split(':'); s=stores[int(i)]; await state.clear(); await state.update_data(kind=kind,store=s)
 rows=sql('SELECT * FROM products WHERE store=? AND active=1',s).fetchall(); await c.answer(); await c.message.answer(tr(c.from_user.id,'Mahsulotni tanlang','Выберите товар'),reply_markup=kb([(r[lang(c.from_user.id)],f'prod:{r["id"]}:{kind}') for r in rows]))
@dp.callback_query(F.data.startswith('prod:'))
async def product(c:CallbackQuery,state:FSMContext):
 _,i,kind=c.data.split(':'); p=sql('SELECT * FROM products WHERE id=? AND active=1',i).fetchone(); await c.answer()
 if not p: return await c.message.answer('Mahsulot mavjud emas / Товар недоступен')
 uid=c.from_user.id; await state.clear(); await state.update_data(kind=kind,store=p['store'],product=p['uz'],amount=p['amount'] if kind=='cash' else 0)
 if kind=='cash':
  await c.message.answer(f"{p['store']} — {p[lang(uid)]}\n{p['amount']:,} so‘m\n\n"+tr(uid,'Rasmli, haqqoniy sharh qoldiring. Sharh e’lon qilingan bo‘lishi kerak. «Qoldirilgan sharhlar» bo‘limidan skrinshot oling. 3 kun ichida ariza yuboring. Har bir sharh uchun bir marta cashback. Rasmsiz sharh uchun cashback berilmaydi. Ariza 3 kun ichida ko‘riladi, tasdiqlangan to‘lov 3 kun ichida amalga oshiriladi.','Оставьте честный отзыв с фото. Отзыв должен быть опубликован. Сделайте скриншот из раздела оставленных отзывов. Подайте заявку в течение 3 дней. Один кешбэк за отзыв. Без фото кешбэк не начисляется. Рассмотрение и выплата после одобрения — до 3 дней каждый.'),reply_markup=kb([(tr(uid,'✅ Roziman','✅ Согласен'),'accept'),(tr(uid,'📸 Yo‘riqnoma','📸 Инструкция'),'guide')]))
 else:
  cats=['Ishlamayapti / Не работает','Noto‘g‘ri tovar / Не тот товар','To‘plam to‘liq emas / Неполный комплект','Shikastlangan / Повреждён','Foydalanish / Использование','Qaytarish / Возврат','Boshqa / Другое']; await c.message.answer(tr(uid,'Muammo turi','Тип проблемы'),reply_markup=kb([(x,f'cat:{j}') for j,x in enumerate(cats)])); await state.update_data(cats=cats)
@dp.callback_query(F.data=='guide')
async def guide(c:CallbackQuery):
 await c.answer(); await c.message.answer(tr(c.from_user.id,'Uzum → Profil → Qoldirilgan sharhlar → mahsulot sharhini oching va to‘liq skrinshot oling.','Uzum → Профиль → Оставленные отзывы → откройте отзыв и сделайте полный скриншот.'))
@dp.callback_query(F.data=='accept')
async def accept(c:CallbackQuery,state:FSMContext):
 await c.answer(); d=await state.get_data()
 if d.get('kind')!='cash': return
 await state.set_state(Flow.review); await c.message.answer(tr(c.from_user.id,'Sharh skrinshotini yuboring','Отправьте скриншот отзыва'))
@dp.message(Flow.review,F.photo)
async def review(m:Message,state:FSMContext):
 await state.update_data(media='photo:'+m.photo[-1].file_id); await state.set_state(Flow.card); await m.answer(tr(m.from_user.id,'16 xonali karta raqamini kiriting','Введите 16 цифр номера карты'))
@dp.message(Flow.card,F.text)
async def card(m:Message,state:FSMContext):
 n=re.sub(r'[ -]','',m.text)
 if not re.fullmatch(r'\d{16}',n): return await m.answer('16 raqam / 16 цифр')
 await state.update_data(card=n); await state.set_state(Flow.owner); await m.answer(tr(m.from_user.id,'Karta egasi ism-familiyasi','Имя и фамилия владельца карты'))
@dp.message(Flow.owner,F.text)
async def owner(m:Message,state:FSMContext):
 await state.update_data(owner=m.text); await submit(m,state)
@dp.callback_query(F.data.startswith('cat:'))
async def cat(c:CallbackQuery,state:FSMContext):
 d=await state.get_data(); await c.answer()
 if not d.get('cats'): return
 await state.update_data(category=d['cats'][int(c.data.split(':')[1])]); await c.message.answer(tr(c.from_user.id,'Salbiy sharh qoldirganmisiz?','Оставили отрицательный отзыв?'),reply_markup=kb([('Ha / Да','neg:yes'),('Yo‘q / Нет','neg:no')]))
@dp.callback_query(F.data.startswith('neg:'))
async def neg(c:CallbackQuery,state:FSMContext):
 await c.answer(); yes=c.data.endswith('yes'); await state.update_data(negative=yes)
 await state.set_state(Flow.negative if yes else Flow.detail); await c.message.answer(tr(c.from_user.id,'Salbiy sharh skrinshotini yuboring' if yes else 'Muammoni yozing','Отправьте скриншот отзыва' if yes else 'Опишите проблему'))
@dp.message(Flow.negative,F.photo)
async def negphoto(m:Message,state:FSMContext):
 await state.update_data(negative_media='photo:'+m.photo[-1].file_id); await state.set_state(Flow.detail); await m.answer(tr(m.from_user.id,'Muammoni yozing','Опишите проблему'))
@dp.message(Flow.detail,F.text)
async def detail(m:Message,state:FSMContext):
 await state.update_data(detail=m.text); await state.set_state(Flow.evidence); await m.answer(tr(m.from_user.id,'Rasm yoki video yuboring','Отправьте фото или видео'),reply_markup=kb([('Rasm/video yo‘q / Нет','skip')]))
@dp.message(Flow.evidence,F.photo|F.video)
async def evidence(m:Message,state:FSMContext):
 await state.update_data(media='photo:'+m.photo[-1].file_id if m.photo else 'video:'+m.video.file_id); await submit(m,state)
@dp.callback_query(F.data=='skip')
async def skip(c:CallbackQuery,state:FSMContext):
 await c.answer(); await submit(c.message,state,c.from_user)
async def sendmedia(uid,media):
 if media:
  typ,f=media.split(':',1); await (bot.send_photo(uid,f) if typ=='photo' else bot.send_video(uid,f))
async def submit(m,state,user=None):
 u=user or m.from_user; d=await state.get_data()
 if not d.get('product'): return
 detail=d.get('detail','')
 if d['kind']=='complaint': detail=f"{d.get('category')}\nSalbiy sharh: {d.get('negative')}\n{detail}"
 i=sql('INSERT INTO tickets(uid,kind,store,product,amount,status,detail,media,card,owner,created,username) VALUES(?,?,?,?,?,?,?,?,?,?,?,?) RETURNING id',u.id,d['kind'],d['store'],d['product'],d['amount'],'new',detail,d.get('media'),d.get('card'),d.get('owner'),now(),u.username).fetchone()['id']
 if d.get('negative_media'):
  sql('INSERT INTO history(ticket,sender,body,media,created) VALUES(?,?,?,?,?)',i,'customer','Salbiy sharh',d['negative_media'],now()); await sendmedia(ADMIN,d['negative_media'])
 await state.clear(); ticket=sql('SELECT * FROM tickets WHERE id=?',i).fetchone(); await m.answer(notice(u.id,'received',ticket) if d['kind']=='complaint' else tr(u.id,f'✅ Cashback arizangiz #{i} qabul qilindi. Ariza tekshirilgach, ushbu bot orqali xabar beramiz.',f'✅ Ваша заявка на кешбэк #{i} принята. После проверки мы отправим уведомление здесь.')); await showticket(i)
async def showticket(i):
 r=sql('SELECT * FROM tickets WHERE id=?',i).fetchone()
 if not r:return
 buttons=[]
 if r['kind']=='cash':
  if r['status']=='new': buttons=[('✅ Tasdiqlash',f'act:{i}:approved'),('📷 Rasmsiz sharh',f'act:{i}:no_photo'),('E’lon qilinmagan',f'act:{i}:unpublished'),('Noto‘g‘ri skrinshot',f'act:{i}:bad'),('Boshqa do‘kon',f'act:{i}:wrong'),('Takroriy',f'act:{i}:duplicate'),('Muddati o‘tgan',f'act:{i}:expired'),('Rad etish',f'act:{i}:rejected')]
  elif r['status']=='approved': buttons=[('💳 To‘landi',f'act:{i}:paid')]
 else: buttons=[(x,f'act:{i}:{s}') for x,s in [('Ko‘rib chiqilmoqda','processing'),('Hal qilindi','resolved'),('Yopish','closed'),('Qayta ochish','new')]]+ [('📋 Tayyor javoblar',f'tchoose:{i}')]
 buttons += [('✍️ Javob yozish',f'msg:{i}'),('Tarix',f'hist:{i}')]
 await sendmedia(ADMIN,r['media']); await bot.send_message(ADMIN,f"#{i} | {r['store']} | {r['product']}\n{r['status']} | {r['amount']} so‘m\n@{r['username'] or '-'} ID {r['uid']}\n{r['detail']}\n{r['card'] or ''} {r['owner'] or ''}\n{r['created']}",reply_markup=kb(buttons))
# Customer-facing replies are keyed by admin action, with complete Uzbek/Russian texts.
# These are sent automatically according to the customer's saved language.
CUSTOMER_NOTICES = {
 'approved': ('✅ Cashback tasdiqlandi!',
  "🎉 Hurmatli mijoz!\n\nCashback olish uchun yuborgan arizangiz tekshirildi va tasdiqlandi.\n\n📋 Ariza: #{raqam}\n🏪 Do‘kon: {dokon}\n📦 Mahsulot: {mahsulot}\n💰 Cashback: {summa} so‘m\n💳 Karta: {karta}\n\nTasdiqlangan cashback 3 kun ichida kartangizga o‘tkaziladi. To‘lov amalga oshirilgach, ushbu bot orqali sizga alohida xabar yuboramiz.\n\n💚 Ishonchingiz uchun rahmat!",
  "🎉 Уважаемый покупатель!\n\nМы проверили и одобрили вашу заявку на кешбэк.\n\n📋 Заявка: #{raqam}\n🏪 Магазин: {dokon}\n📦 Товар: {mahsulot}\n💰 Кешбэк: {summa} сум\n💳 Карта: {karta}\n\nОдобренная сумма будет перечислена на вашу карту в течение 3 дней. После перевода мы отправим отдельное уведомление в этом боте.\n\n💚 Спасибо за доверие!"),
 'paid': ('💳 Cashback to‘landi',
  "💳 Hurmatli mijoz!\n\nSizning cashback arizangiz bo‘yicha to‘lov amalga oshirildi.\n\n📋 Ariza: #{raqam}\n🏪 Do‘kon: {dokon}\n📦 Mahsulot: {mahsulot}\n💰 To‘langan summa: {summa} so‘m\n💳 Karta: {karta}\n📅 To‘lov sanasi: {sana}\n\nIltimos, karta balansingizni tekshiring. Mablag‘ ko‘rinmasa, bank operatsiyasi aks etishini biroz tekshirib, so‘ng botdagi «Shikoyat qoldirish» bo‘limi orqali bizga murojaat qilishingiz mumkin.\n\n💚 Xaridingiz uchun rahmat!",
  "💳 Уважаемый покупатель!\n\nКешбэк по вашей заявке выплачен.\n\n📋 Заявка: #{raqam}\n🏪 Магазин: {dokon}\n📦 Товар: {mahsulot}\n💰 Выплачено: {summa} сум\n💳 Карта: {karta}\n📅 Дата выплаты: {sana}\n\nПожалуйста, проверьте баланс карты. Если поступление не отображается, обратитесь через раздел «Жалоба» в этом боте.\n\n💚 Спасибо за покупку!"),
 'no_photo': ('📷 Rasmli sharh mavjud emas',
  "📷 Hurmatli mijoz!\n\nCashback arizangizni tekshirdik. Afsuski, Uzum Marketda e’lon qilingan sharhingizda mahsulot rasmi mavjud emas.\n\n📌 Dastur shartiga ko‘ra, cashback uchun mahsulotning haqiqiy fotosurati qo‘shilgan sharh talab etiladi.\n\n✅ Nima qilish kerak?\n1. Uzum Market ilovasida tegishli sharhni oching.\n2. Sharhingizga mahsulotning haqiqiy rasmini qo‘shing.\n3. Yangilangan sharh e’lon qilingach, «Qoldirilgan sharhlar» bo‘limidan yangi skrinshot oling.\n4. Botimiz orqali qayta ariza yuboring (muddati haqidagi shartni ham hisobga oling).\n\n❌ Hozirgi arizangiz tasdiqlanmadi. Tushunganingiz uchun rahmat!",
  "📷 Уважаемый покупатель!\n\nМы проверили заявку, но в опубликованном отзыве на Uzum Market нет фотографии товара.\n\n📌 Для участия в программе требуется отзыв с реальной фотографией товара.\n\n✅ Что сделать?\n1. Откройте соответствующий отзыв в приложении Uzum Market.\n2. Добавьте реальное фото товара.\n3. После публикации обновления сделайте новый скриншот в разделе «Оставленные отзывы».\n4. Подайте заявку повторно с учётом установленного срока подачи.\n\n❌ Текущая заявка не одобрена. Спасибо за понимание!"),
 'bad': ('📸 Skrinshot noto‘g‘ri',
  "📸 Hurmatli mijoz!\n\nArizangizga biriktirilgan skrinshotdan sharhingizni to‘liq tekshira olmadik: mahsulot, sharh yoki unga ilova qilingan foto yetarlicha aniq ko‘rinmagan.\n\n✅ To‘g‘ri skrinshot olish uchun:\n1. Uzum Market ilovasini oching.\n2. Profil → «Qoldirilgan sharhlar» bo‘limiga kiring.\n3. Tegishli mahsulot sharhini oching.\n4. Mahsulot nomi va rasmli sharh aniq ko‘rinadigan to‘liq skrinshot oling.\n5. Bot orqali qayta murojaat qiling.\n\n❌ Hozirgi ariza tasdiqlanmadi. Yordamingiz uchun rahmat!",
  "📸 Уважаемый покупатель!\n\nПо приложенному скриншоту мы не смогли полностью проверить отзыв: товар, отзыв или фотография видны недостаточно чётко.\n\n✅ Как сделать правильный скриншот:\n1. Откройте Uzum Market.\n2. Перейдите в профиль → «Оставленные отзывы».\n3. Откройте отзыв о нужном товаре.\n4. Сделайте полный скриншот, где чётко видны товар и отзыв с фотографией.\n5. Подайте заявку повторно.\n\n❌ Текущая заявка не одобрена. Спасибо!"),
 'unpublished': ('🕒 Sharh e’lon qilinmagan',
  "🕒 Hurmatli mijoz!\n\nArizangizni tekshirish vaqtida sharhingiz Uzum Marketda e’lon qilinganini tasdiqlay olmadik. Sharh hali moderatsiyada bo‘lishi mumkin.\n\n✅ Iltimos, ilovadagi sharh holatini tekshiring. E’lon qilingach, «Qoldirilgan sharhlar» bo‘limidan mahsulot va sharh aniq ko‘rinadigan yangi skrinshot oling va qayta murojaat qiling.\n\n❌ Hozirgi ariza tasdiqlanmadi. Tushunganingiz uchun rahmat!",
  "🕒 Уважаемый покупатель!\n\nПри проверке нам не удалось подтвердить публикацию вашего отзыва на Uzum Market. Возможно, отзыв ещё находится на модерации.\n\n✅ Проверьте статус отзыва. После публикации сделайте скриншот из раздела «Оставленные отзывы», где видны товар и отзыв, и подайте заявку повторно.\n\n❌ Текущая заявка не одобрена. Спасибо за понимание!"),
 'wrong': ('🏪 Boshqa do‘kon mahsuloti',
  "🏪 Hurmatli mijoz!\n\nTekshiruvga ko‘ra, yuborgan sharhingiz arizada tanlangan do‘konga tegishli emas.\n\n📌 Cashback dasturi faqat ELtro, Vibron va 710 Market do‘konlaridagi belgilangan mahsulotlarga amal qiladi.\n\n✅ Mahsulotni aynan qaysi do‘kondan xarid qilganingizni tekshiring. Agar uchta do‘konimizdan biri bo‘lsa, botdan to‘g‘ri do‘kon va mahsulotni tanlab, tegishli skrinshot bilan qayta ariza yuboring. Qarorda xatolik bor deb hisoblasangiz, shikoyat bo‘limiga yozing.\n\n❌ Hozirgi ariza tasdiqlanmadi. Rahmat!",
  "🏪 Уважаемый покупатель!\n\nПри проверке выяснилось, что отзыв относится не к магазину, указанному в заявке.\n\n📌 Программа действует только для указанных товаров магазинов ELtro, Vibron и 710 Market.\n\n✅ Проверьте магазин покупки. Если это один из наших магазинов, выберите его и нужный товар в боте, затем подайте заявку с соответствующим скриншотом. При ошибке проверки обратитесь через раздел жалоб.\n\n❌ Текущая заявка не одобрена. Спасибо!"),
 'duplicate': ('🔁 Takroriy ariza',
  "🔁 Hurmatli mijoz!\n\nTekshiruvga ko‘ra, aynan ushbu sharh bo‘yicha ilgari cashback arizasi yuborilgan yoki cashback to‘lab berilgan.\n\n📌 Bitta sharh uchun cashback faqat bir marta beriladi. Shu sababli takroriy arizani tasdiqlay olmaymiz.\n\nAgar bu boshqa xarid yoki boshqa sharh bo‘lsa, botdagi «Shikoyat qoldirish» bo‘limida farqini tushuntirib, tegishli ma’lumotlarni yuboring.\n\n❌ Hozirgi arizangiz rad etildi. Tushunganingiz uchun rahmat!",
  "🔁 Уважаемый покупатель!\n\nПроверка показала, что по этому отзыву заявка уже подавалась либо кешбэк был выплачен.\n\n📌 За один отзыв кешбэк предоставляется только один раз, поэтому повторную заявку одобрить нельзя.\n\nЕсли это другая покупка или отдельный отзыв, объясните ситуацию в разделе «Жалоба» и приложите необходимые сведения.\n\n❌ Текущая заявка отклонена. Спасибо!"),
 'expired': ('⏰ Ariza muddati o‘tgan',
  "⏰ Hurmatli mijoz!\n\nArizangizni ko‘rib chiqdik. Dasturimiz shartlariga ko‘ra, rasmli sharh e’lon qilingan kundan boshlab 3 kun ichida cashback arizasi yuborilishi kerak.\n\nTekshiruvga ko‘ra, ariza ushbu muddatdan keyin yuborilgan. Shuning uchun uni tasdiqlay olmadik.\n\nKeyingi xaridlarda sharh e’lon qilingan sanani hisobga olishingizni so‘raymiz. Agar sana noto‘g‘ri aniqlangan deb o‘ylasangiz, shikoyat bo‘limi orqali dalil yuborishingiz mumkin.\n\n💚 Tushunganingiz uchun rahmat!",
  "⏰ Уважаемый покупатель!\n\nПо правилам программы заявку на кешбэк нужно отправить в течение 3 дней с даты публикации отзыва с фотографией.\n\nПроверка показала, что заявка подана позже установленного срока, поэтому она не одобрена.\n\nПри следующих покупках учитывайте дату публикации. Если считаете, что дата определена неверно, отправьте подтверждение через раздел «Жалоба».\n\n💚 Спасибо за понимание!"),
 'rejected': ('❌ Boshqa sabab bilan rad etildi',
  "❗ Hurmatli mijoz!\n\nCashback arizangiz tekshirildi, biroq quyidagi sababga ko‘ra tasdiqlanmadi:\n\n📌 Rad etilish sababi: {sabab}\n\nAgar tushunarsiz jihatlar bo‘lsa yoki qarorda xatolik deb hisoblasangiz, botdagi «Shikoyat qoldirish» bo‘limi orqali murojaat qilishingiz mumkin. Holatni yana bir bor o‘rganib chiqamiz.\n\n💚 Tushunganingiz uchun rahmat!",
  "❗ Уважаемый покупатель!\n\nВаша заявка на кешбэк была проверена, однако не одобрена по следующей причине:\n\n📌 Причина отказа: {sabab}\n\nЕсли причина непонятна или вы считаете решение ошибочным, обратитесь в разделе «Жалоба». Мы повторно изучим ситуацию.\n\n💚 Спасибо за понимание!"),
 'received': ('📩 Shikoyat qabul qilindi',
  "📩 Hurmatli mijoz!\n\nMurojaatingiz muvaffaqiyatli qabul qilindi va tegishli do‘kon mas’uliga yuborildi.\n\n🏪 Do‘kon: {dokon}\n📋 Murojaat raqami: #{raqam}\n📌 Holati: Yangi murojaat\n\nMasalani ko‘rib chiqamiz. Qo‘shimcha ma’lumot zarur bo‘lsa, shu bot orqali siz bilan bog‘lanamiz. Yuzaga kelgan noqulaylik uchun uzr so‘raymiz.\n\n💚 Sabringiz uchun rahmat!",
  "📩 Уважаемый покупатель!\n\nВаше обращение принято и передано ответственному сотруднику выбранного магазина.\n\n🏪 Магазин: {dokon}\n📋 Номер обращения: #{raqam}\n📌 Статус: Новое обращение\n\nМы изучим ситуацию. При необходимости запросим дополнительные сведения через этот бот. Приносим извинения за неудобства.\n\n💚 Спасибо за терпение!"),
 'processing': ('⏳ Shikoyat ko‘rib chiqilmoqda',
  "⏳ Hurmatli mijoz!\n\nSizning murojaatingiz mas’ul xodimimiz tomonidan ko‘rib chiqilmoqda.\n\n📋 Murojaat raqami: #{raqam}\n🏪 Do‘kon: {dokon}\n\nHozirda holatni tekshirib, mavjud yechimlarni aniqlayapmiz. Zarur bo‘lsa, qo‘shimcha rasm, video yoki xarid ma’lumotlarini shu bot orqali so‘raymiz. Natija haqida shu yerda xabar beramiz.\n\n💚 Hamkorligingiz uchun rahmat!",
  "⏳ Уважаемый покупатель!\n\nВаше обращение рассматривается ответственным сотрудником.\n\n📋 Номер обращения: #{raqam}\n🏪 Магазин: {dokon}\n\nМы проверяем ситуацию и возможные решения. При необходимости запросим фото, видео или информацию о покупке в этом боте. О результате сообщим здесь же.\n\n💚 Спасибо за сотрудничество!"),
 'resolved': ('✅ Shikoyat hal qilindi',
  "✅ Hurmatli mijoz!\n\nSizning murojaatingiz ko‘rib chiqildi va mas’ul xodim tomonidan hal qilingan deb belgilandi.\n\n📋 Murojaat raqami: #{raqam}\n🏪 Do‘kon: {dokon}\n\nIltimos, muammo haqiqatdan ham bartaraf etilganini tekshirib ko‘ring. Agar yordam yetarli bo‘lmagan yoki muammo davom etayotgan bo‘lsa, shu bot orqali bizga yozing — masalani qayta ko‘rib chiqamiz.\n\n💚 Fikr-mulohazangiz biz uchun muhim!",
  "✅ Уважаемый покупатель!\n\nВаше обращение рассмотрено и отмечено сотрудником как решённое.\n\n📋 Номер обращения: #{raqam}\n🏪 Магазин: {dokon}\n\nПроверьте, устранена ли проблема. Если помощь не решила вопрос, напишите нам через этот бот — мы вернёмся к рассмотрению.\n\n💚 Ваше мнение важно для нас!"),
 'closed': ('📁 Shikoyat yopildi',
  "📁 Hurmatli mijoz!\n\nSizning murojaatingiz bo‘yicha ko‘rib chiqish yakunlandi.\n\n📋 Murojaat raqami: #{raqam}\n🏪 Do‘kon: {dokon}\n📌 Holati: Yopilgan\n\nMurojaat jarayonida hamkorlik qilganingiz uchun rahmat. Agar shu masala bo‘yicha yana yordam kerak bo‘lsa, bot orqali yozing yoki murojaatni qayta ochish uchun bizga xabar bering.\n\n💚 Bizni tanlaganingiz uchun rahmat!",
  "📁 Уважаемый покупатель!\n\nРассмотрение вашего обращения завершено.\n\n📋 Номер обращения: #{raqam}\n🏪 Магазин: {dokon}\n📌 Статус: Закрыто\n\nСпасибо за сотрудничество. Если помощь по этому вопросу понадобится снова, напишите нам через бот или попросите повторно открыть обращение.\n\n💚 Спасибо за доверие!"),
 'new': ('🔄 Shikoyat qayta ochildi',
  "🔄 Hurmatli mijoz!\n\nMurojaatingiz qayta ochildi va mas’ul xodimga yuborildi.\n\n📋 Murojaat raqami: #{raqam}\n🏪 Do‘kon: {dokon}\n📌 Holati: Qayta ko‘rib chiqilmoqda\n\nMuammo to‘liq hal bo‘lmagani uchun afsusdamiz. Vaziyatni yana o‘rganamiz. Zarur bo‘lsa, qo‘shimcha ma’lumotlarni shu bot orqali yuborishingiz mumkin.\n\n💚 Sabringiz uchun rahmat!",
  "🔄 Уважаемый покупатель!\n\nВаше обращение повторно открыто.\n\n📋 Номер обращения: #{raqam}\n🏪 Магазин: {dokon}\n📌 Статус: Повторное рассмотрение\n\nНам жаль, что проблема ещё не решена полностью. Мы вновь изучим ситуацию. При необходимости отправьте дополнительные сведения в этом боте.\n\n💚 Спасибо за терпение!")
}

# The 14 default responses live in PostgreSQL and can be changed without code edits.
def seed_automatic_replies():
 for code, (title, uz, ru) in CUSTOMER_NOTICES.items():
  sql('INSERT INTO automatic_replies(code,title,uz,ru) VALUES(?,?,?,?) ON CONFLICT(code) DO NOTHING',code,title,uz,ru)

seed_automatic_replies()

# Only known field tokens are substituted; arbitrary text from admin is preserved verbatim.
RESPONSE_FIELDS = re.compile(r'\{(summa|amount|mahsulot|dokon|raqam|karta|sana|sabab)\}')
def fill_reply(text, ticket, reason=''):
 card=ticket.get('card') or ''
 data={'summa':f"{ticket.get('amount',0):,}".replace(',',' '),'amount':f"{ticket.get('amount',0):,}".replace(',',' '),
       'mahsulot':ticket.get('product') or '—','dokon':ticket.get('store') or '—',
       'raqam':str(ticket.get('id','—')),'karta':('•••• '+card[-4:]) if len(card)>=4 else '—',
       'sana':(ticket.get('paid_at') or now())[:10], 'sabab':reason or '—'}
 return RESPONSE_FIELDS.sub(lambda m:str(data[m.group(1)]),text)

def notice(uid, status, ticket, reason=''):
 row=sql('SELECT uz,ru FROM automatic_replies WHERE code=?',status).fetchone()
 if not row:
  defaults=CUSTOMER_NOTICES.get(status)
  if not defaults:return ''
  u,r=defaults[1:]
 else:u,r=row['uz'],row['ru']
 return fill_reply(tr(uid,u,r),ticket,reason)

async def send_ticket_notice(ticket, status, reason=''):
 body=notice(ticket['uid'],status,ticket,reason)
 if body: await bot.send_message(ticket['uid'],body)

@dp.callback_query(F.data.startswith('act:'))
async def act(c:CallbackQuery,state:FSMContext):
 if c.from_user.id!=ADMIN:return await c.answer('Ruxsat yo‘q',show_alert=True)
 _,i,s=c.data.split(':'); r=sql('SELECT * FROM tickets WHERE id=?',i).fetchone(); await c.answer()
 if not r:return await c.message.answer('Ariza topilmadi.')
 if r['kind']=='cash':
  if s=='rejected' and r['status']=='new':
   await state.clear();await state.update_data(reject_id=int(i),reject_step='uz');await state.set_state(Flow.reject)
   return await c.message.answer(f'❌ #{i} ariza uchun rad etish sababini O‘ZBEKCHA yozing. Keyin ruschasini so‘rayman. Bekor qilish: /cancel')
  if s=='paid' and r['status']=='approved':
   sql("UPDATE tickets SET status='paid',paid_at=? WHERE id=? AND status='approved'",now(),i)
  elif r['status']=='new' and s in ('approved','no_photo','bad','unpublished','wrong','duplicate','expired'):
   sql('UPDATE tickets SET status=? WHERE id=?','approved' if s=='approved' else 'rejected',i)
  else:return await c.message.answer('Bu ariza holati allaqachon o‘zgartirilgan.')
 else:
  if s not in ('processing','resolved','closed','new'):return
  sql('UPDATE tickets SET status=? WHERE id=?',s,i)
 r=sql('SELECT * FROM tickets WHERE id=?',i).fetchone()
 await send_ticket_notice(r,s)
 await c.message.edit_reply_markup(reply_markup=None)
 await showticket(i)

@dp.message(Flow.reject,F.text)
async def reject_reason(m:Message,state:FSMContext):
 if m.from_user.id!=ADMIN:return
 reason=m.text.strip()
 if len(reason)<5:return await m.answer('Iltimos, sababni batafsilroq yozing (kamida 5 belgi).')
 d=await state.get_data(); i=d.get('reject_id')
 r=sql('SELECT * FROM tickets WHERE id=?',i).fetchone() if i else None
 if not r or r['kind']!='cash' or r['status']!='new':
  await state.clear();return await m.answer('Ariza topilmadi yoki holati o‘zgargan.')
 if d.get('reject_step')=='uz':
  await state.update_data(reject_reason_uz=reason,reject_step='ru')
  return await m.answer('🇷🇺 Endi xuddi shu rad etish sababini RUSCHA yozing. Rus tilini tanlagan mijozga shu tarjima yuboriladi:')
 reason_uz=d.get('reject_reason_uz') or reason
 reason_ru=reason
 sql("UPDATE tickets SET status=?,detail=COALESCE(detail,'') || ? WHERE id=?",'rejected','\nRad etish sababi: '+reason_uz,i)
 r=sql('SELECT * FROM tickets WHERE id=?',i).fetchone()
 await send_ticket_notice(r,'rejected',reason_ru if lang(r['uid'])=='ru' else reason_uz)
 await state.clear();await m.answer(f'✅ #{i} ariza rad etildi. Mijoz tanlagan tilda sabab yuborildi.')
 await showticket(i)

@dp.message(F.text.in_(ADMIN_MENU))
async def adminmenu(m:Message,state:FSMContext):
 if m.from_user.id!=ADMIN:return
 await state.clear()
 if m.text==ADMIN_MENU[3]:return await m.answer('Davr',reply_markup=kb([(x,'report:'+s) for x,s in [('Bugun','today'),('Kecha','yesterday'),('Shu hafta','week'),('Shu oy','month'),('O‘tgan oy','previous'),('Istalgan davr','custom'),('Barcha davr','all')]]))
 if m.text==ADMIN_MENU[4]:return await m.answer('📋 Shablonlarni boshqarish turini tanlang:',reply_markup=kb([('🔔 Avtomatik javoblarni tahrirlash','tauto:list'),('💬 Shikoyat tayyor javoblari','tshops')]))
 mode=['cash','complaint','products'][ADMIN_MENU.index(m.text)]; await m.answer('Do‘kon',reply_markup=kb([(s,f'adm:{mode}:{i}') for i,s in enumerate(stores)]))
@dp.callback_query(F.data.startswith('adm:'))
async def adm(c:CallbackQuery,state:FSMContext):
 if c.from_user.id!=ADMIN:return await c.answer('Forbidden')
 _,mode,i=c.data.split(':'); s=stores[int(i)]; await c.answer()
 if mode=='products':
  rows=sql('SELECT * FROM products WHERE store=?',s).fetchall(); await c.message.answer(s,reply_markup=kb([('➕ Qo‘shish',f'add:{i}')]+[(f"{r['uz']} — {r['amount']} ({'faol' if r['active'] else 'yashirin'})",f'edit:{r["id"]}') for r in rows]))
 else: await c.message.answer(s,reply_markup=kb([(x,f'list:{mode}:{i}:{x}') for x in (['new','approved','paid','rejected','all'] if mode=='cash' else ['new','processing','waiting','resolved','closed','all'])]))
@dp.callback_query(F.data.startswith('list:'))
async def listing(c:CallbackQuery):
 if c.from_user.id!=ADMIN:return await c.answer('Forbidden')
 _,mode,i,status=c.data.split(':'); rows=sql('SELECT * FROM tickets WHERE kind=? AND store=? AND (?=\'all\' OR status=?) ORDER BY id DESC LIMIT 50',mode,stores[int(i)],status,status).fetchall(); await c.answer(); await c.message.answer('Oxirgi 50 ariza' if rows else 'Ariza yo‘q',reply_markup=kb([(f"#{r['id']} {r['product']} — {r['status']}",f'view:{r["id"]}') for r in rows]) if rows else None)
@dp.callback_query(F.data.startswith('view:'))
async def view(c:CallbackQuery):
 if c.from_user.id!=ADMIN:return await c.answer('Forbidden')
 await c.answer(); await showticket(c.data.split(':')[1])
@dp.callback_query(F.data.startswith('edit:'))
async def edit(c:CallbackQuery):
 if c.from_user.id!=ADMIN:return await c.answer('Forbidden')
 i=c.data.split(':')[1]; await c.answer(); await c.message.answer('Mahsulotni boshqarish',reply_markup=kb([(x,f'field:{i}:{s}') for x,s in [('UZ nom','uz'),('RU nom','ru'),('Summa','amount'),('Yashirish','hide'),('Faollashtirish','show'),('O‘chirish (arxiv)','hide')]]))
@dp.callback_query(F.data.startswith('field:')|F.data.startswith('add:'))
async def field(c:CallbackQuery,state:FSMContext):
 if c.from_user.id!=ADMIN:return await c.answer('Forbidden')
 await c.answer(); parts=c.data.split(':'); await state.clear()
 if parts[0]=='add': await state.update_data(store=stores[int(parts[1])],step='uz'); prompt='O‘zbekcha nom'
 else:
  _,i,f=parts
  if f in ('hide','show'): sql('UPDATE products SET active=? WHERE id=?',int(f=='show'),i); return await c.message.answer('Saqlandi')
  await state.update_data(pid=i,step=f); prompt='Yangi qiymat'
 await state.set_state(Flow.edit); await c.message.answer(prompt)
@dp.message(Flow.edit,F.text)
async def editvalue(m:Message,state:FSMContext):
 if m.from_user.id!=ADMIN:return
 d=await state.get_data(); f=d['step']; v=m.text.strip()
 if f=='amount':
  if not v.isdigit() or int(v)<=0:return await m.answer('Musbat son kiriting')
  v=int(v)
 if d.get('pid'): sql(f'UPDATE products SET {f}=? WHERE id=?',v,d['pid'])
 elif f=='uz': await state.update_data(uz=v,step='ru'); return await m.answer('Ruscha nom')
 elif f=='ru': await state.update_data(ru=v,step='amount'); return await m.answer('Cashback summasi')
 else: sql('INSERT INTO products(store,uz,ru,amount) VALUES(?,?,?,?)',d['store'],d['uz'],d['ru'],v)
 await state.clear(); await m.answer('Saqlandi')
def report(a,b):
 rows=sql("SELECT store,SUM(amount) AS total FROM tickets WHERE status='paid' AND paid_at>=? AND paid_at<? GROUP BY store",a,b).fetchall(); sums={r['store']:r['total'] for r in rows}; return f'📊 Cashback hisoboti\n{a[:10]} — {(datetime.fromisoformat(b)-timedelta(days=1)).date()}\n'+ '\n'.join(f'{s}: {sums.get(s,0):,} so‘m' for s in stores)+f'\nJami: {sum(sums.values()):,} so‘m'
def bounds(mode):
 t=datetime.now(TZ).replace(hour=0,minute=0,second=0,microsecond=0); first=t.replace(day=1)
 return {'today':(t,t+timedelta(days=1)),'yesterday':(t-timedelta(days=1),t),'week':(t-timedelta(days=t.weekday()),t+timedelta(days=1)),'month':(first,t+timedelta(days=1)),'previous':((first-timedelta(days=1)).replace(day=1),first),'all':(t.replace(year=2000,month=1,day=1),t+timedelta(days=1))}[mode]
@dp.callback_query(F.data.startswith('report:'))
async def rep(c:CallbackQuery,state:FSMContext):
 if c.from_user.id!=ADMIN:return await c.answer('Forbidden')
 await c.answer(); mode=c.data.split(':')[1]
 if mode=='custom': await state.set_state(Flow.dates); return await c.message.answer('DD.MM.YYYY - DD.MM.YYYY')
 a,b=bounds(mode); await c.message.answer(report(a.isoformat(),b.isoformat()))
@dp.message(Flow.dates,F.text)
async def dates(m:Message,state:FSMContext):
 if m.from_user.id!=ADMIN:return
 try:
  x,y=m.text.split('-'); a=datetime.strptime(x.strip(),'%d.%m.%Y').replace(tzinfo=TZ); b=datetime.strptime(y.strip(),'%d.%m.%Y').replace(tzinfo=TZ)+timedelta(days=1); assert a<b
 except (ValueError,AssertionError):return await m.answer('DD.MM.YYYY - DD.MM.YYYY')
 await state.clear(); await m.answer(report(a.isoformat(),b.isoformat()))
async def monthly():
 a,b=bounds('previous'); await bot.send_message(ADMIN,report(a.isoformat(),b.isoformat()))
# Templates are shared by default, can be scoped to one store, and are editable in PostgreSQL.
DEFAULT_TEMPLATES = [
 ('👤 Telegram lichkasini so‘rash',
  'Assalomu alaykum! Murojaatingiz bo‘yicha siz bilan batafsil bog‘lanmoqchimiz. Iltimos, Telegram username’ingizni (@username) yuboring. Agar username bo‘lmasa, shu bot orqali javob qaytarishingiz mumkin. Telefon raqamingizni yuborishingiz shart emas. Rahmat!',
  'Здравствуйте! Хотим подробно разобраться с вашим обращением. Пожалуйста, отправьте ваш Telegram username (@username). Если его нет, отвечайте прямо в этом боте. Указывать номер телефона необязательно. Спасибо!'),
 ('🧾 Xarid chekini so‘rash',
  'Assalomu alaykum! Xaridingizni tekshirish uchun Uzum Market buyurtma raqamini yoki xarid cheki skrinshotini yuboring. Skrinshotda buyurtma va mahsulot ko‘rinsa kifoya. Bank karta ma’lumotlari kabi shaxsiy ma’lumotlarni yashirishingiz mumkin. Rahmat!',
  'Здравствуйте! Для проверки покупки отправьте номер заказа Uzum Market либо скриншот чека. Достаточно, чтобы были видны заказ и товар. Личные платёжные данные можно скрыть. Спасибо!'),
 ('📸 Foto yoki video so‘rash',
  'Assalomu alaykum! Muammoni aniqroq o‘rganishimiz uchun mahsulotdagi nosozlikni ko‘rsatadigan foto yoki qisqa video yuboring. Iltimos, mahsulot va muammo aniq ko‘rinsin. Imkon bo‘lsa, muammo qachon yuzaga kelishini ham yozing. Rahmat!',
  'Здравствуйте! Чтобы точнее разобраться в ситуации, пришлите фото или короткое видео неисправности. Пожалуйста, покажите сам товар и проблему. По возможности уточните, когда она возникает. Спасибо!'),
 ('🔄 Qaytarishga rozilik',
  'Assalomu alaykum! Murojaatingizni ko‘rib chiqdik, mahsulotni qaytarishga rozimiz. Uni Uzum Market topshirish punktiga barcha aksessuarlari va mavjud qadoqlari bilan olib boring. Xodimga mahsulotda nosozlik borligini ayting. Qaytarish va pulni qaytarish Uzum Market tartibi bo‘yicha amalga oshiriladi. Savol bo‘lsa, shu bot orqali yozing.',
  'Здравствуйте! Мы рассмотрели ваше обращение и согласны принять товар на возврат. Передайте его в пункт выдачи Uzum Market со всеми аксессуарами и имеющейся упаковкой. Сообщите сотруднику о неисправности. Возврат товара и средств оформляется по правилам Uzum Market. Если возникнут вопросы, напишите в этот бот.'),
 ('🔋 Batareya tez tugayapti',
  'Assalomu alaykum! Batareya tez tugayotgani haqidagi murojaatingizni oldik. Iltimos, qurilmani to‘liq zaryadlab, odatiy foydalanishda qancha vaqtda quvvati kamayishini tekshiring. Zaryadlash boshlangan va tugagan vaqtni ham yozib yuboring. Agar muammo davom etsa, holatni aks ettiruvchi rasm yoki video yuboring — qo‘shimcha tekshiramiz.',
  'Здравствуйте! Получили сообщение о быстром разряде батареи. Полностью зарядите устройство и проверьте, как быстро уменьшается заряд при обычном использовании. Укажите время зарядки и разрядки. Если проблема сохраняется, пришлите фото или видео — мы рассмотрим ситуацию подробнее.'),
 ('🔌 Mahsulot zaryad olmayapti',
  'Assalomu alaykum! Zaryadlashdagi muammoni tekshirib ko‘raylik. Iltimos, mos kabel va adapter bilan ulab ko‘ring, portda chang yoki shikast yo‘qligini tashqi tomondan tekshiring. Portga metall buyum tiqmang. Boshqa mos kabel bilan ham ishlamasa, muammoning qisqa videosini yuboring. Sizga keyingi yechimni aytamiz.',
  'Здравствуйте! Давайте проверим проблему с зарядкой. Попробуйте совместимые кабель и адаптер, осмотрите разъём снаружи на загрязнения или повреждения. Не вставляйте металлические предметы в разъём. Если зарядка не идёт и с другим совместимым кабелем, отправьте короткое видео — подскажем дальнейшие действия.'),
 ('🎧 Naushnikning bir tomoni ishlamayapti',
  'Assalomu alaykum! Naushnikning bir tomoni ishlamayotganini tushundik. Iltimos, ikkala naushnikni ham g‘ilofida to‘liq zaryadlang, telefondagi Bluetooth ro‘yxatidan qurilmani o‘chirib, qayta ulang. Agar muammo saqlansa, qaysi tomoni ishlamayotganini va imkon bo‘lsa qisqa videoni yuboring. Qaytarish masalasini ham ko‘rib chiqamiz.',
  'Здравствуйте! Понимаем, что один наушник не работает. Полностью зарядите оба наушника в кейсе, удалите устройство из списка Bluetooth на телефоне и подключите заново. Если это не поможет, уточните, какая сторона не работает, и по возможности пришлите короткое видео. Мы также рассмотрим вопрос возврата.'),
 ('⌚ Soat telefonga ulanmayapti',
  'Assalomu alaykum! Soat ulanmayotgan bo‘lsa, iltimos, soat va telefonda Bluetooth yoqilganini tekshiring. Soat uchun ko‘rsatilgan mos ilova orqali ulanishga harakat qiling; telefonning oddiy Bluetooth menyusidan ulash har doim ham yetarli bo‘lmaydi. Soat modeli, telefon modeli va ekranda chiqqan xatoni yuboring. Shunga qarab aniq yordam beramiz.',
  'Здравствуйте! Если часы не подключаются, проверьте Bluetooth на часах и телефоне. Попробуйте подключение через приложение, предусмотренное для модели часов: обычного меню Bluetooth может быть недостаточно. Укажите модель часов, телефона и ошибку на экране — подскажем точные шаги.'),
 ('📦 Noto‘g‘ri mahsulot kelgan',
  'Assalomu alaykum! Buyurtmangizda noto‘g‘ri mahsulot kelgani uchun uzr so‘raymiz. Iltimos, buyurtma raqamini, kelgan mahsulot rasmini va qadoqdagi yorliq rasmini yuboring. Ma’lumotlarni tekshirib, Uzum Market orqali almashtirish yoki qaytarishning mavjud tartibini tushuntiramiz.',
  'Здравствуйте! Приносим извинения за неверно доставленный товар. Отправьте номер заказа, фото полученного товара и этикетки на упаковке. Мы проверим информацию и подскажем доступный порядок возврата или обмена через Uzum Market.'),
 ('🧩 To‘plam to‘liq emas',
  'Assalomu alaykum! To‘plamdagi yetishmayotgan qism haqida xabar berganingiz uchun rahmat. Iltimos, quti ichidagi barcha buyumlarni bir joyga qo‘yib suratga oling va aynan qaysi element yetishmayotganini yozing. Buyurtma raqamini ham yuborsangiz, komplektatsiyani tekshirishimiz osonlashadi.',
  'Здравствуйте! Спасибо, что сообщили о неполном комплекте. Сфотографируйте все предметы из коробки вместе и уточните, какого именно элемента не хватает. По возможности добавьте номер заказа — это поможет нам проверить комплектацию.'),
 ('💔 Mahsulot shikastlangan',
  'Assalomu alaykum! Mahsulot shikastlangan holda kelgani uchun afsusdamiz. Iltimos, shikastlangan joyning aniq rasmini, mahsulotning umumiy ko‘rinishini va qadoq rasmini yuboring. Tekshiruvdan keyin Uzum Market orqali qaytarish tartibini tushuntirib beramiz.',
  'Здравствуйте! Нам жаль, что товар оказался повреждён. Пожалуйста, отправьте чёткое фото повреждения, общее фото товара и упаковки. После проверки объясним порядок возврата через Uzum Market.'),
 ('🙏 Noqulaylik uchun uzr',
  'Assalomu alaykum! Yuzaga kelgan noqulaylik uchun uzr so‘raymiz. Murojaatingizni e’tiborsiz qoldirmaymiz: holatni tekshirib, mavjud yechimlar haqida aynan shu bot orqali ma’lumot beramiz. Sabr-toqatingiz va tushunishingiz uchun rahmat.',
  'Здравствуйте! Приносим извинения за доставленные неудобства. Мы внимательно рассмотрим ваше обращение и сообщим о возможных решениях прямо в этом боте. Спасибо за терпение и понимание.'),
 ('✅ Muammo hal bo‘lganini so‘rash',
  'Assalomu alaykum! Oldingi murojaatingiz bo‘yicha berilgan tavsiyalar yordam berdimi? Iltimos, muammo to‘liq hal bo‘lganini yoki hali ham saqlanayotganini yozing. Agar muammo davom etsa, sizga yordam berishni davom ettiramiz.',
  'Здравствуйте! Помогли ли рекомендации по вашему обращению? Пожалуйста, сообщите, решена ли проблема полностью или сохраняется. Если проблема осталась, мы продолжим помогать вам.'),
]

def seed_response_templates():
 if sql("SELECT 1 FROM meta WHERE k='response_templates_v1'").fetchone():
  return
 for title, uz, ru in DEFAULT_TEMPLATES:
  sql('INSERT INTO response_templates(store,title,uz,ru) VALUES(?,?,?,?)',None,title,uz,ru)
 sql("INSERT INTO meta(k,v) VALUES('response_templates_v1','1') ON CONFLICT(k) DO NOTHING")

seed_response_templates()

def template_buttons(scope, ticket_id=None):
 store = None if scope == 'all' else stores[int(scope)]
 rows = sql('SELECT * FROM response_templates WHERE active=1 AND (store IS NULL OR store=?) ORDER BY id',store).fetchall() if store else sql('SELECT * FROM response_templates WHERE active=1 ORDER BY id').fetchall()
 return rows

@dp.callback_query(F.data=='tshops')
async def choose_template_store(c:CallbackQuery):
 if c.from_user.id!=ADMIN:return await c.answer('Ruxsat yo‘q',show_alert=True)
 await c.answer();await c.message.answer('📋 Shikoyat shablonlari uchun do‘konni tanlang:',reply_markup=kb([('🌐 Barcha do‘konlar','tmanage:all')]+[(s,f'tmanage:{i}') for i,s in enumerate(stores)]))

@dp.callback_query(F.data=='tauto:list')
async def auto_list(c:CallbackQuery):
 if c.from_user.id!=ADMIN:return await c.answer('Ruxsat yo‘q',show_alert=True)
 await c.answer(); rows=sql('SELECT * FROM automatic_replies ORDER BY code').fetchall()
 await c.message.answer('🔔 Avtomatik javobni tahrirlash uchun tanlang:',reply_markup=kb([(r['title'],f'tauto:{r["code"]}') for r in rows]))

@dp.callback_query(F.data.startswith('tauto:'))
async def auto_detail(c:CallbackQuery):
 if c.from_user.id!=ADMIN:return await c.answer('Ruxsat yo‘q',show_alert=True)
 code=c.data.split(':',1)[1]; r=sql('SELECT * FROM automatic_replies WHERE code=?',code).fetchone();await c.answer()
 if not r:return await c.message.answer('Javob topilmadi.')
 await c.message.answer(f"🔔 {r['title']}\n\n🇺🇿 {r['uz'][:1200]}\n\n🇷🇺 {r['ru'][:1200]}",reply_markup=kb([('✏️ Sarlavhani o‘zgartirish',f'tafield:{code}:title'),('🇺🇿 O‘zbekcha javob',f'tafield:{code}:uz'),('🇷🇺 Ruscha javob',f'tafield:{code}:ru'),('⬅️ Barcha avtomatik javoblar','tauto:list')]))

@dp.callback_query(F.data.startswith('tafield:'))
async def auto_field(c:CallbackQuery,state:FSMContext):
 if c.from_user.id!=ADMIN:return await c.answer('Ruxsat yo‘q',show_alert=True)
 _,code,field=c.data.split(':')
 if code not in CUSTOMER_NOTICES or field not in ('title','uz','ru'):return await c.answer('Xato')
 await c.answer();await state.clear();await state.update_data(auto_code=code,auto_field=field)
 await state.set_state(Flow.auto_edit)
 await c.message.answer({'title':'Yangi sarlavhani kiriting:','uz':'Yangi o‘zbekcha to‘liq matnni kiriting:','ru':'Yangi ruscha to‘liq matnni kiriting:'}[field]+'\n\nO‘zgaruvchilar: {raqam}, {dokon}, {mahsulot}, {summa}, {karta}, {sana}, {sabab}\nBekor qilish: /cancel')

@dp.message(Flow.auto_edit,F.text)
async def auto_value(m:Message,state:FSMContext):
 if m.from_user.id!=ADMIN:return
 v=m.text.strip();d=await state.get_data();f=d.get('auto_field');code=d.get('auto_code')
 if not code or f not in ('title','uz','ru'):return
 if not 3<=len(v)<=3500:return await m.answer('Matn 3–3500 belgi bo‘lsin.')
 sql(f'UPDATE automatic_replies SET {f}=? WHERE code=?',v,code)
 await state.clear();await m.answer('✅ O‘zgartirish saqlandi. Endi mijozlarga yangi matn yuboriladi.')

@dp.callback_query(F.data.startswith('tmanage:'))
async def template_manage(c:CallbackQuery):
 if c.from_user.id != ADMIN: return await c.answer('Ruxsat yo‘q',show_alert=True)
 scope=c.data.split(':',1)[1]; await c.answer()
 rows=template_buttons(scope)
 options=[('➕ Yangi shablon qo‘shish', f'tnew:{scope}')]
 options += [(r['title'][:55], f'tedit:{r["id"]}') for r in rows]
 await c.message.answer('📋 Shablonlarni boshqarish. Kerakli shablonni tanlang:',reply_markup=kb(options))

@dp.callback_query(F.data.startswith('tnew:'))
async def template_new(c:CallbackQuery,state:FSMContext):
 if c.from_user.id != ADMIN: return await c.answer('Ruxsat yo‘q',show_alert=True)
 scope=c.data.split(':',1)[1]
 await c.answer(); await state.clear()
 await state.update_data(template_scope=scope, template_step='title')
 await state.set_state(Flow.template_edit)
 await c.message.answer('➕ Yangi shablon nomini kiriting (masalan: 🔋 Zaryad muammosi). Bekor qilish: /cancel')

@dp.callback_query(F.data.startswith('tedit:'))
async def template_edit_menu(c:CallbackQuery):
 if c.from_user.id != ADMIN: return await c.answer('Ruxsat yo‘q',show_alert=True)
 i=c.data.split(':')[1]; r=sql('SELECT * FROM response_templates WHERE id=?',i).fetchone()
 await c.answer()
 if not r: return await c.message.answer('Shablon topilmadi.')
 await c.message.answer(f"📋 {r['title']}\n\n🇺🇿 {r['uz'][:1400]}\n\n🇷🇺 {r['ru'][:1400]}",reply_markup=kb([('✏️ Nomini o‘zgartirish',f'tfield:{i}:title'),('🇺🇿 O‘zbekcha matn',f'tfield:{i}:uz'),('🇷🇺 Ruscha matn',f'tfield:{i}:ru'),('🗑 Shablonni o‘chirish',f'tdeleteconfirm:{i}')]))

@dp.callback_query(F.data.startswith('tfield:'))
async def template_field(c:CallbackQuery,state:FSMContext):
 if c.from_user.id != ADMIN: return await c.answer('Ruxsat yo‘q',show_alert=True)
 _,i,f=c.data.split(':')
 if f not in ('title','uz','ru'): return await c.answer('Noto‘g‘ri')
 await c.answer(); await state.clear()
 await state.update_data(template_id=int(i),template_step=f)
 await state.set_state(Flow.template_edit)
 await c.message.answer({'title':'Yangi nomni kiriting:','uz':'To‘liq o‘zbekcha matnni yuboring:','ru':'Полный текст на русском языке:'}[f]+'\nBekor qilish: /cancel')

@dp.message(Flow.template_edit,F.text)
async def template_value(m:Message,state:FSMContext):
 if m.from_user.id != ADMIN: return
 d=await state.get_data(); value=m.text.strip()
 if len(value)<3 or len(value)>3500: return await m.answer('Matn uzunligi 3–3500 belgi bo‘lsin.')
 if d.get('template_id'):
  field=d['template_step']
  if field not in ('title','uz','ru'): return
  sql(f'UPDATE response_templates SET {field}=? WHERE id=?',value,d['template_id'])
  await state.clear(); return await m.answer('✅ Shablon yangilandi.')
 step=d.get('template_step')
 if step=='title':
  await state.update_data(title=value,template_step='uz')
  return await m.answer('🇺🇿 O‘zbekcha to‘liq javob matnini kiriting:')
 if step=='uz':
  await state.update_data(uz=value,template_step='ru')
  return await m.answer('🇷🇺 Теперь введите полный русский текст:')
 if step=='ru':
  scope=d['template_scope']; store=None if scope=='all' else stores[int(scope)]
  sql('INSERT INTO response_templates(store,title,uz,ru) VALUES(?,?,?,?)',store,d['title'],d['uz'],value)
  await state.clear(); return await m.answer('✅ Shablon saqlandi. Endi shikoyat oynasidan yuborishingiz mumkin.')

@dp.callback_query(F.data.startswith('tdeleteconfirm:'))
async def template_delete_confirm(c:CallbackQuery):
 if c.from_user.id != ADMIN: return await c.answer('Ruxsat yo‘q',show_alert=True)
 i=c.data.split(':')[1]; await c.answer()
 await c.message.answer('Shablonni o‘chirishni tasdiqlaysizmi? Oldingi yuborilgan xabarlar saqlanadi.',reply_markup=kb([('✅ Ha, o‘chirish',f'tdelete:{i}'),('❌ Yo‘q',f'tedit:{i}')]))

@dp.callback_query(F.data.startswith('tdelete:'))
async def template_delete(c:CallbackQuery):
 if c.from_user.id != ADMIN: return await c.answer('Ruxsat yo‘q',show_alert=True)
 i=c.data.split(':')[1]; await c.answer()
 sql('UPDATE response_templates SET active=0 WHERE id=?',i)
 await c.message.answer('🗑 Shablon ro‘yxatdan olib tashlandi.')

@dp.callback_query(F.data.startswith('tchoose:'))
async def template_choose_for_ticket(c:CallbackQuery):
 if c.from_user.id != ADMIN: return await c.answer('Ruxsat yo‘q',show_alert=True)
 ticket=c.data.split(':')[1]; r=sql('SELECT * FROM tickets WHERE id=?',ticket).fetchone()
 await c.answer()
 if not r or r['kind']!='complaint': return await c.message.answer('Shikoyat topilmadi.')
 rows=sql('SELECT * FROM response_templates WHERE active=1 AND (store IS NULL OR store=?) ORDER BY id',r['store']).fetchall()
 await c.message.answer('📋 Yuborish uchun shablonni tanlang:',reply_markup=kb([(t['title'][:55],f'tpreview:{ticket}:{t["id"]}') for t in rows]) if rows else None)

@dp.callback_query(F.data.startswith('tpreview:'))
async def template_preview(c:CallbackQuery):
 if c.from_user.id != ADMIN: return await c.answer('Ruxsat yo‘q',show_alert=True)
 _,ticket,tid=c.data.split(':'); await c.answer()
 r=sql('SELECT * FROM tickets WHERE id=?',ticket).fetchone()
 t=sql('SELECT * FROM response_templates WHERE id=? AND active=1',tid).fetchone()
 if not r or r['kind']!='complaint' or not t or (t['store'] is not None and t['store']!=r['store']):return await c.message.answer('Shablon yoki shikoyat topilmadi.')
 body=tr(r['uid'],t['uz'],t['ru'])
 await c.message.answer('👁 Mijozga yuboriladigan matn:\n\n'+body,reply_markup=kb([('✅ Yuborish',f'tsend:{ticket}:{tid}'),('⬅️ Boshqa shablon',f'tchoose:{ticket}')]))

@dp.callback_query(F.data.startswith('tsend:'))
async def template_send(c:CallbackQuery):
 if c.from_user.id != ADMIN: return await c.answer('Ruxsat yo‘q',show_alert=True)
 _,ticket,tid=c.data.split(':'); await c.answer()
 r=sql('SELECT * FROM tickets WHERE id=?',ticket).fetchone()
 t=sql('SELECT * FROM response_templates WHERE id=? AND active=1',tid).fetchone()
 if not r or r['kind']!='complaint' or not t or (t['store'] is not None and t['store']!=r['store']):return await c.message.answer('Shablon yoki shikoyat topilmadi.')
 await deliver(ticket,ADMIN,tr(r['uid'],t['uz'],t['ru']),None)
 await c.message.edit_reply_markup(reply_markup=None)
 await c.message.answer('✅ Shablon mijozga yuborildi.')

@dp.callback_query(F.data.startswith('msg:')|F.data.startswith('tpl:')|F.data.startswith('hist:')|F.data.startswith('respond:'))
async def messaging(c:CallbackQuery,state:FSMContext):
 parts=c.data.split(':'); mode,i=parts[:2]; r=sql('SELECT * FROM tickets WHERE id=?',i).fetchone(); uid=c.from_user.id
 if not r or (uid!=ADMIN and (mode!='respond' or uid!=r['uid'])):return await c.answer('Forbidden')
 await c.answer()
 if mode=='hist':
  rows=sql('SELECT * FROM history WHERE ticket=? ORDER BY id DESC LIMIT 30',i).fetchall()
  for h in reversed(rows): await c.message.answer(f"{h['sender']}: {h['body']}"); await sendmedia(ADMIN,h['media'])
  return
 if mode=='tpl':
  templates={
   'contact': ('Assalomu alaykum! Muammoingizni batafsil o‘rganish va siz bilan bog‘lanish uchun Telegram username’ingizni (@username) yuboring. Agar username bo‘lmasa, shu yerda xabar qoldiring — siz bilan bot orqali yozishamiz.', 'Здравствуйте! Чтобы подробнее разобраться в ситуации и связаться с вами, отправьте ваш Telegram username (@username). Если username отсутствует, напишите здесь — мы продолжим общение через бота.'),
   'receipt': ('Assalomu alaykum! Murojaatingizni tezroq tekshirish uchun Uzum Marketdagi buyurtma raqami yoki xarid chekining skrinshotini yuborishingizni so‘raymiz. Shaxsiy to‘lov ma’lumotlarini yashirishingiz mumkin. Rahmat!', 'Здравствуйте! Для проверки обращения, пожалуйста, отправьте номер заказа Uzum Market или скриншот чека. Личные платёжные данные можно скрыть. Спасибо!'),
   'media': ('Assalomu alaykum! Muammoni aniqroq tushunishimiz uchun mahsulotdagi nosozlikni ko‘rsatadigan foto yoki qisqa video yuboring. Iltimos, mahsulotning o‘zi va muammo yaqqol ko‘rinsin. Rahmat!', 'Здравствуйте! Для уточнения проблемы отправьте, пожалуйста, фото или короткое видео неисправности. Важно, чтобы товар и сама проблема были хорошо видны. Спасибо!'),
   'return': ('Assalomu alaykum! Mahsulotni qaytarishga rozimiz. Iltimos, uni Uzum Market topshirish punktiga olganingizdagidek, barcha aksessuarlari va mavjud qadoqlari bilan topshiring. Xodimga mahsulot nosozligi sabab qaytarilayotganini ayting. Qaytarish va pulni tiklash tartibi Uzum Market qoidalari bo‘yicha amalga oshiriladi. Qo‘shimcha savol bo‘lsa, shu bot orqali yozing.', 'Здравствуйте! Мы согласны принять товар на возврат. Пожалуйста, передайте его в пункт выдачи Uzum Market в полной комплектации, со всеми аксессуарами и имеющейся упаковкой. Сообщите сотруднику о неисправности товара. Возврат и перечисление средств выполняются по правилам Uzum Market. Если будут вопросы, напишите нам через этот бот.')
  }; body=tr(r['uid'],*templates[parts[2]]); await deliver(i,ADMIN,body,None); return
 await state.set_state(Flow.message); await state.update_data(ticket=i); await c.message.answer('Xabar yuboring:' if uid==ADMIN else tr(uid,'Xabar yuboring','Отправьте сообщение'))
async def deliver(i,sender,body,media):
 r=sql('SELECT * FROM tickets WHERE id=?',i).fetchone(); target=r['uid'] if sender==ADMIN else ADMIN; sql('INSERT INTO history(ticket,sender,body,media,created) VALUES(?,?,?,?,?)',i,'admin' if sender==ADMIN else 'customer',body,media,now()); await sendmedia(target,media); await bot.send_message(target,f'#{i}: {body}',reply_markup=kb([('Javob / Ответ',f'{"respond" if sender==ADMIN else "msg"}:{i}')]))
 if r['kind']=='complaint' and r['status'] not in ('closed','resolved'):sql('UPDATE tickets SET status=? WHERE id=?','waiting' if sender==ADMIN else 'processing',i)
@dp.message(Flow.message,F.text|F.photo|F.video)
async def message(m:Message,state:FSMContext):
 d=await state.get_data(); media='photo:'+m.photo[-1].file_id if m.photo else 'video:'+m.video.file_id if m.video else None; await deliver(d['ticket'],m.from_user.id,m.text or m.caption or '',media); await state.clear(); await m.answer('✅ Yuborildi' if m.from_user.id==ADMIN else tr(m.from_user.id,'✅ Yuborildi','✅ Отправлено'))
@dp.message(F.text.in_(['📋 Mening arizalarim','📋 Мои заявки']))
async def mine(m:Message):
 rows=sql('SELECT * FROM tickets WHERE uid=? ORDER BY id DESC LIMIT 20',m.from_user.id).fetchall(); await m.answer('\n'.join(f"#{r['id']} {r['store']} {r['product']} — {r['status']}" for r in rows) or 'Ariza yo‘q / Нет заявок')
@dp.message(F.text=='🌐 Til / Язык')
async def change(m:Message,state:FSMContext): await start(m,state)
@dp.message()
async def fallback(m:Message): await m.answer(tr(m.from_user.id,'Menyudan kerakli bo‘limni tanlang yoki /start bosing.','Выберите раздел меню или нажмите /start.'))
async def main():
 scheduler=AsyncIOScheduler(timezone=TZ); scheduler.add_job(monthly,'cron',day=1,hour=9,minute=0); scheduler.start(); await dp.start_polling(bot)
if __name__=='__main__': asyncio.run(main())
