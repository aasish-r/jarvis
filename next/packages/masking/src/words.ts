// Words that are never a name or a place. A capitalised word outside this list leaves as a placeholder, so a
// missing everyday word only over-hides (the person can tap to show it); it never lets a name out.

const list = (s: string) => s.trim().split(/\s+/);

export const MONTH_WORDS = new Set(
  list(`january february march april may june july august september october november december
  jan feb mar apr jun jul aug sep sept oct nov dec`),
);
export const WEEKDAY_WORDS = new Set(
  list(`monday tuesday wednesday thursday friday saturday sunday mondays tuesdays wednesdays thursdays fridays
  saturdays sundays mon tue tues wed thu thur thurs fri sat sun weekend weekends weekday weekdays`),
);

export const COMMON = new Set(
  list(`
  a an the and or but if then so as at by for from in into of off on onto out over to up with without within
  about above after again against all almost also always am any anyone anything are around away back be because
  been before being below between both can cannot could did do does doing done down during each either else
  enough even ever every few first get gets getting go goes going gone got had has have having he her here hers
  him his how i i'm i've i'll i'd id im ive ill it its it's itself just keep kind last least less let like little
  lot lots make many maybe me might mine more most much must my myself near need never new next no none nor not
  now off often once one only other our ours ourselves own past per perhaps please plus possibly probably quite
  rather really same she should since some something sometime sometimes somewhere soon still such than that
  that's their theirs them themselves there there's these they this those though through till too toward towards
  under until upon us very via was we we're we've well were what what's when where whether which while who whom
  whose why will would yes yet you your yours yourself thing things stuff way ways want wants wanted wish hope
  hoping think thinking thought considering consider plan plans planning planned should shall try trying tried
  need needs needed know knows sure okay ok hey hi hello thanks thank sorry also again already almost around
  approx approximately roughly about each every everyday daily weekly monthly yearly annual annually
  today tomorrow tonight yesterday morning afternoon evening night noon midnight day days week weeks month months
  year years hour hours hr hrs minute minutes min mins time times twice thrice once double half quarter
  early late mid middle end start starting beginning begin begins starts ends ending finish finishes
  zero two three four five six seven eight nine ten eleven twelve dozen hundred thousand lakh lakhs lac crore
  am pm st nd rd th
  big small long short quick slow good bad great fine free busy full open closed new old next previous last
  real main whole same different important special usual regular extra
  i me my mine we us our ours you your yours he him his she her hers they them their
  mom mum mother dad father papa mama parents parent sister brother sis bro sibling siblings son daughter kids
  kid child children baby wife husband partner spouse girlfriend boyfriend fiance fiancee family cousin cousins
  aunt uncle niece nephew grandma grandpa grandmother grandfather granny nani nana dadi dada in-laws friend
  friends colleague colleagues boss team neighbour neighbor neighbours flatmate roommate landlord guest guests
  people someone everyone anybody nobody
  trip trips travel travelling traveling holiday holidays vacation getaway break weekend tour visit visiting
  flight flights train bus drive road ride cab taxi airport station hotel stay home house flat apartment room
  office work job shift meeting meetings call calls interview review deadline project projects launch client
  wedding weddings marriage engagement reception party parties birthday anniversary function ceremony festival
  dinner lunch breakfast brunch coffee tea drinks drink date dates movie movies film show shows concert gig play
  game match class classes lesson lessons course school college exam exams test tests study studying practice
  run runs running long jog jogging race marathon half walk walking hike hiking trek trekking swim swimming gym
  workout yoga pilates cycle cycling ride training train sport sports football cricket tennis badminton
  doctor dentist appointment checkup check-up therapy physio haircut salon clinic hospital
  shop shops shopping store market groceries grocery laptop phone car bike scooter tv fridge sofa furniture
  gift gifts present presents clothes shoes book books ticket tickets
  money cash bank account card balance savings saving salary pay paid payday payment payments bill bills rent emi
  loan fee fees deposit insurance premium tax taxes subscription budget spend spending spent cost costs price
  income bonus refund cheque transfer upi credit debit fund funds investment sip interest
  buy buying bought sell selling sold get pay paying save saving earn earning
  go going went come coming came see seeing meet meeting meets catch leave leaving return returning back
  move moving shift shifting fix fixing finish start learn learning teach teaching cook cooking clean cleaning
  hours opens opening open close closing install installation repair setup
  rest sleep nap off leave chores errands
  otp pin emi sip upi atm gst tv pc ac ok eta asap fyi diy km kms kg
  teen teens appt appts bday bdays b'day tmrw tmr tmrw nite frnd frnds abt mtg mtgs pls plz thx wknd wk wks hr approx doc docs
  send sends sending sent owe owes owed owing lend lends lending borrow borrows borrowing remind reminder book
  booked booking text texted mail mailed email message pick picking picked drop dropping dropped collect renew
  renewal order ordered cancel cancelled sort sorted check checked submit apply pack packing call called ring tell
  told ask asked help helping plan finish finished take taking took put bring bringing brought need maybe
  read reading write writing watch watching play playing visit wait waiting chapter page pages flat bus retreat
  quoted quote gave give giving left came come had owe ring dinner car repair repairs advance fridge sofa auto
  parking flowers app shoes haircut chai turning turn turns
  piano guitar violin chess pottery painting dance dancing music singing supplier freelance garden
  gardening kitchen
  `),
);

/** Lower-case, curly apostrophes made straight, a trailing "'s" dropped. */
export function base(word: string): string {
  return word.toLowerCase().replace(/[’‘]/g, "'").replace(/'s$/, "");
}

export const known = (word: string): boolean => {
  const w = base(word);
  return COMMON.has(w) || MONTH_WORDS.has(w) || WEEKDAY_WORDS.has(w) || COMMON.has(w.replace(/s$/, ""));
};
