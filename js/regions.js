// The four regions of the Cams sheet (docs/design.md, Cam picker). One flat list under these headings, in this order.
// Japan is its own region. Asia Pacific covers East, Southeast and South Asia plus Oceania. Europe includes the United
// Kingdom (and, so no fifth heading is needed, the few cams from Africa and the Middle East). Americas covers North,
// Central and South America and the Caribbean.
//
// | Region       | Countries (sheet, snapshot, fixture and js/data.js, plus likely additions)                               |
// | ------------ | -------------------------------------------------------------------------------------------------------- |
// | Japan        | Japan                                                                                                    |
// | Asia Pacific | Hong Kong, China, Taiwan, South Korea, Singapore, Thailand, Vietnam, Malaysia, Indonesia, Philippines,   |
// |              | Cambodia, India, Nepal, Sri Lanka, Macau, Mongolia, Australia, New Zealand, Fiji, French Polynesia, Guam |
// | Europe       | United Kingdom, Ireland, France, Italy, Netherlands, Portugal, Spain, Greece, Croatia, Germany, ...      |
// | Americas     | United States, Canada, Mexico, Brazil, Argentina, Chile, Peru, Colombia, Puerto Rico, ...               |
//
// A country not in the table falls back to the cam's IANA timezone (Asia/Tokyo is Japan, America/ is Americas,
// Europe/, Africa/ and Atlantic/ are Europe, Asia/, Australia/ and Pacific/ are Asia Pacific, except Pacific/Honolulu).
// A cam with neither goes in Asia Pacific, the honest fit for most of the list outside Japan. Never a fifth heading.

export const REGIONS = ["Japan", "Asia Pacific", "Europe", "Americas"];

const BY_COUNTRY = new Map();
const add = (region, names) => names.forEach((n) => BY_COUNTRY.set(n.toLowerCase(), region));
add("Japan", ["Japan"]);
add("Asia Pacific", [
  "Hong Kong", "China", "Taiwan", "South Korea", "Korea", "Singapore", "Thailand", "Vietnam", "Viet Nam", "Malaysia",
  "Indonesia", "Philippines", "Cambodia", "Laos", "Myanmar", "India", "Nepal", "Sri Lanka", "Maldives", "Macau", "Macao",
  "Mongolia", "Australia", "New Zealand", "Fiji", "French Polynesia", "Guam", "Papua New Guinea", "Samoa", "Tonga",
]);
add("Europe", [
  "United Kingdom", "UK", "England", "Scotland", "Wales", "Northern Ireland", "Ireland", "France", "Italy", "Netherlands",
  "Portugal", "Spain", "Greece", "Croatia", "Germany", "Austria", "Switzerland", "Belgium", "Luxembourg", "Denmark",
  "Norway", "Sweden", "Finland", "Iceland", "Poland", "Czech Republic", "Czechia", "Slovakia", "Hungary", "Slovenia",
  "Romania", "Bulgaria", "Serbia", "Montenegro", "Bosnia and Herzegovina", "Albania", "North Macedonia", "Estonia",
  "Latvia", "Lithuania", "Malta", "Monaco", "San Marino", "Vatican City", "Liechtenstein", "Andorra", "Cyprus", "Turkey",
  "Turkiye", "Ukraine", "Georgia", "Israel", "United Arab Emirates", "Egypt", "Morocco", "South Africa", "Kenya",
]);
add("Americas", [
  "United States", "USA", "US", "Canada", "Mexico", "Brazil", "Argentina", "Chile", "Peru", "Colombia", "Ecuador",
  "Bolivia", "Uruguay", "Paraguay", "Venezuela", "Costa Rica", "Panama", "Guatemala", "Belize", "Honduras",
  "Nicaragua", "El Salvador", "Cuba", "Puerto Rico", "Dominican Republic", "Jamaica", "Bahamas", "Barbados", "Aruba",
  "Curacao", "Bermuda", "Cayman Islands", "US Virgin Islands", "Greenland",
]);

/** The region heading for a cam: by country, then by timezone, then Asia Pacific. */
export function regionOf(cam) {
  const country = String((cam && cam.country) || "").trim().toLowerCase();
  if (country && BY_COUNTRY.has(country)) return BY_COUNTRY.get(country);
  const tz = String((cam && cam.timezone) || "");
  if (tz === "Asia/Tokyo") return "Japan";
  if (/^America\//.test(tz) || tz === "Pacific/Honolulu") return "Americas";
  if (/^(Europe|Africa|Atlantic)\//.test(tz)) return "Europe";
  return "Asia Pacific";
}
