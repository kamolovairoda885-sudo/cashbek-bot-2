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
ADMIN_MENU=['💰 Cashback arizalari','📩 Shikoyatlar','📦 Mahsulotlarni boshqarish','📊 Cashback hisoboti']
class Flow(StatesGroup):
 review=State(); card=State(); owner=State(); detail=State(); negative=State(); evidence=State(); edit=State(); dates=State(); message=State()
async def menu(m):
 uid=m.from_user.id
 await m.answer(tr(uid,'Menyuni tanlang','Выберите меню'),reply_markup=reply(ADMIN_MENU if uid==ADMIN else [tr(uid,'🎁 Cashback olish','🎁 Получить кешбэк'),tr(uid,'📝 Shikoyat qoldirish','📝 Жалоба'),tr(uid,'📋 Mening arizalarim','📋 Мои заявки'),'🌐 Til / Язык']))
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
 await state.clear(); await m.answer(tr(u.id,f'Ariza #{i} qabul qilindi',f'Заявка #{i} принята')); await showticket(i)
async def showticket(i):
 r=sql('SELECT * FROM tickets WHERE id=?',i).fetchone()
 if not r:return
 buttons=[]
 if r['kind']=='cash':
  if r['status']=='new': buttons=[('✅ Tasdiqlash',f'act:{i}:approved'),('📷 Rasmsiz sharh',f'act:{i}:no_photo'),('E’lon qilinmagan',f'act:{i}:unpublished'),('Noto‘g‘ri skrinshot',f'act:{i}:bad'),('Boshqa do‘kon',f'act:{i}:wrong'),('Takroriy',f'act:{i}:duplicate'),('Muddati o‘tgan',f'act:{i}:expired'),('Rad etish',f'act:{i}:rejected')]
  elif r['status']=='approved': buttons=[('💳 To‘landi',f'act:{i}:paid')]
 else: buttons=[(x,f'act:{i}:{s}') for x,s in [('Ko‘rib chiqilmoqda','processing'),('Hal qilindi','resolved'),('Yopish','closed'),('Qayta ochish','new')]]+[(x,f'tpl:{i}:{s}') for x,s in [('Telegram lichkasini so‘rash','contact'),('Chek so‘rash','receipt'),('Rasm/video so‘rash','media'),('Qaytarishga rozilik','return')]]
 buttons += [('✍️ Javob yozish',f'msg:{i}'),('Tarix',f'hist:{i}')]
 await sendmedia(ADMIN,r['media']); await bot.send_message(ADMIN,f"#{i} | {r['store']} | {r['product']}\n{r['status']} | {r['amount']} so‘m\n@{r['username'] or '-'} ID {r['uid']}\n{r['detail']}\n{r['card'] or ''} {r['owner'] or ''}\n{r['created']}",reply_markup=kb(buttons))
@dp.callback_query(F.data.startswith('act:'))
async def act(c:CallbackQuery):
 if c.from_user.id!=ADMIN:return await c.answer('Forbidden')
 _,i,s=c.data.split(':'); r=sql('SELECT * FROM tickets WHERE id=?',i).fetchone(); await c.answer()
 if not r:return
 if r['kind']=='cash':
  if s=='paid' and r['status']=='approved': sql("UPDATE tickets SET status='paid',paid_at=? WHERE id=? AND status='approved'",now(),i)
  elif r['status']=='new' and s!='paid': sql('UPDATE tickets SET status=? WHERE id=?', 'approved' if s=='approved' else 'rejected',i)
  else:return
 else: sql('UPDATE tickets SET status=? WHERE id=?',s,i)
 uid=r['uid']; msgs={'approved':('Tasdiqlandi. To‘lov 3 kun ichida.','Одобрено. Выплата до 3 дней.'),'paid':('To‘landi','Оплачено'),'no_photo':('Sharhingizda rasm yo‘q. Cashback tasdiqlanmadi.','В отзыве нет фото. Кешбэк не одобрен.'),'unpublished':('Sharh e’lon qilinmagan','Отзыв не опубликован'),'bad':('Skrinshot noto‘g‘ri','Неверный скриншот'),'wrong':('Boshqa do‘kon mahsuloti','Товар другого магазина'),'duplicate':('Takroriy ariza','Повторная заявка'),'expired':('Muddat o‘tgan','Срок истёк'),'rejected':('Rad etildi','Отклонено'),'processing':('Ko‘rib chiqilmoqda','На рассмотрении'),'resolved':('Hal qilindi','Решено'),'closed':('Yopildi','Закрыто'),'new':('Qayta ochildi','Открыто снова')}
 await bot.send_message(uid,f'#{i}: '+tr(uid,*msgs.get(s,(s,s)))); await c.message.edit_reply_markup(reply_markup=None); await showticket(i)
@dp.message(F.text.in_(ADMIN_MENU))
async def adminmenu(m:Message,state:FSMContext):
 if m.from_user.id!=ADMIN:return
 await state.clear()
 if m.text==ADMIN_MENU[3]:return await m.answer('Davr',reply_markup=kb([(x,'report:'+s) for x,s in [('Bugun','today'),('Kecha','yesterday'),('Shu hafta','week'),('Shu oy','month'),('O‘tgan oy','previous'),('Istalgan davr','custom'),('Barcha davr','all')]]))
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
  templates={'contact':('Telegram username’ingizni yuboring, shaxsan bog‘lanamiz.','Отправьте ваш username Telegram для личной связи.'),'receipt':('Xarid chekini yuboring.','Отправьте чек покупки.'),'media':('Qo‘shimcha rasm yoki video yuboring.','Отправьте дополнительное фото или видео.'),'return':('Mahsulotni to‘liq komplektda Uzum punktiga qaytarishingiz mumkin.','Вы можете вернуть товар в полной комплектации в пункт Uzum.')}; body=tr(r['uid'],*templates[parts[2]]); await deliver(i,ADMIN,body,None); return
 await state.set_state(Flow.message); await state.update_data(ticket=i); await c.message.answer(tr(uid,'Xabar yuboring','Отправьте сообщение'))
async def deliver(i,sender,body,media):
 r=sql('SELECT * FROM tickets WHERE id=?',i).fetchone(); target=r['uid'] if sender==ADMIN else ADMIN; sql('INSERT INTO history(ticket,sender,body,media,created) VALUES(?,?,?,?,?)',i,'admin' if sender==ADMIN else 'customer',body,media,now()); await sendmedia(target,media); await bot.send_message(target,f'#{i}: {body}',reply_markup=kb([('Javob / Ответ',f'{"respond" if sender==ADMIN else "msg"}:{i}')]))
 if r['kind']=='complaint' and r['status'] not in ('closed','resolved'):sql('UPDATE tickets SET status=? WHERE id=?','waiting' if sender==ADMIN else 'processing',i)
@dp.message(Flow.message,F.text|F.photo|F.video)
async def message(m:Message,state:FSMContext):
 d=await state.get_data(); media='photo:'+m.photo[-1].file_id if m.photo else 'video:'+m.video.file_id if m.video else None; await deliver(d['ticket'],m.from_user.id,m.text or m.caption or '',media); await state.clear(); await m.answer('Yuborildi / Отправлено')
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
