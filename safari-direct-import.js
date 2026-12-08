// Paste into a DUPLICATE of the working ACRIS Daily shortcut.
// Change the destination only if your deployed tracker has another origin.
const destination = "https://illmilky.github.io/nyc-real-estate-tracker/import.html";
try {
  const rows = [...document.querySelectorAll("tr")]
    .map(row => [...row.cells].map(cell => cell.innerText.trim()))
    .filter(row => row[1] === "QUEENS" && row.length >= 16);
  const range = document.body.innerText.match(/Records\s+(\d+)\s*[-–]\s*(\d+)/i);
  if (!range || rows.length !== Number(range[2])-Number(range[1])+1 || rows.length < 1 || rows.length > 99)
    throw Error("Result page incomplete. Open the Queens DEED results page first.");
  if (!/Document Type:\s*DEED\b/i.test(document.body.innerText))
    throw Error("Expected DEED search results.");
  const payload = {v:1,count:rows.length,rows:rows.map(r=>[r[2],r[5],r[4],r[7],r[8],r[15]])};
  const bytes = new TextEncoder().encode(JSON.stringify(payload));
  const data = btoa(String.fromCharCode(...bytes)).replace(/\+/g,"-").replace(/\//g,"_").replace(/=+$/,"");
  completion(destination+"#acris-v1="+data);
} catch (e) {
  completion("ERROR: "+String(e.message||e));
}
