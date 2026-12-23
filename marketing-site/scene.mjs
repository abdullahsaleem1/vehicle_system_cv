// The picture at the top: a car at a society gate at dusk. Light comes from the lamp on the gatehouse, at the right.
export const scene = (c) => {
  const rtl = c.dir === 'rtl';
  const at = rtl ? 'end' : 'start';
  const x = rtl ? 992 : 796;
  return `<svg class="scene" viewBox="0 0 1440 470" preserveAspectRatio="xMidYMax slice" role="img" aria-label="${c.hero.alt}" direction="ltr">
<defs><linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#006CFD"/><stop offset="1" stop-color="#7DB6FF"/></linearGradient>
<linearGradient id="body" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#d5e2f3"/></linearGradient>
<linearGradient id="glass" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1d3f73"/><stop offset="1" stop-color="#5b8fd1"/></linearGradient>
<clipPath id="arm"><rect x="560" y="246" width="560" height="16" rx="8"/></clipPath></defs>
<rect width="1440" height="470" fill="url(#sky)"/>
<g fill="#5CA2FF"><path d="M0 300h70v-52l46-34 46 34v52h60v-88h96v88h50v-60l54-38 54 38v60h70v-104h84v104h810v170H0z"/></g>
<g fill="#2F83F2"><path d="M0 340q60-70 118-18 40-66 110-18 60-40 104 16 70-52 130 6h978v144H0z"/></g>
<rect y="372" width="1440" height="98" fill="#16335f"/><rect y="372" width="1440" height="7" fill="#C9DDFF"/>
<g fill="#fff"><rect x="40" y="424" width="120" height="8"/><rect x="260" y="424" width="120" height="8"/><rect x="920" y="424" width="120" height="8"/><rect x="1140" y="424" width="120" height="8"/><rect x="1360" y="424" width="80" height="8"/></g>
<path d="M1150 190 760 372h390z" fill="#FFE28A" opacity=".22"/>
<!-- gatehouse -->
<path d="M1120 186h230v186h-230z" fill="#0B2A5C"/><path d="M1120 186h40v186h-40z" fill="#17407f"/><path d="M1096 164h278l-14 26h-250z" fill="#fff"/><path d="M1110 190h250v8h-250z" fill="#9CC4FF"/>
<rect x="1180" y="222" width="96" height="70" rx="4" fill="#FFE28A"/><path d="M1212 292v-22q0-16 16-16t16 16v22z" fill="#0B2A5C"/><circle cx="1228" cy="243" r="11" fill="#0B2A5C"/><rect x="1296" y="232" width="38" height="140" fill="#061B3D"/>
<!-- camera post -->
<rect x="742" y="96" width="10" height="276" fill="#0B2A5C"/><path d="M716 88h62l8 10v18h-70z" fill="#fff"/><path d="M716 106h70v10h-70z" fill="#C9DDFF"/><circle cx="716" cy="102" r="12" fill="#061B3D"/><circle cx="713" cy="99" r="4" fill="#5CA2FF"/>
<path d="M712 106 700 326 780 326z" fill="#fff" opacity=".28"/>
<!-- sign -->
<g><rect x="776" y="136" width="236" height="96" rx="12" fill="#fff"/><rect x="782" y="142" width="224" height="84" rx="8" fill="#0A7A3B"/>
<text x="${x}" y="${rtl ? 178 : 176}" text-anchor="${at}" class="s1">${c.hero.sign[0]}</text><text x="${x}" y="${rtl ? 212 : 206}" text-anchor="${at}" class="s2">${c.hero.sign[1]}</text></g>
<!-- car, seen from the rear corner -->
<ellipse cx="500" cy="398" rx="286" ry="16" fill="#061B3D" opacity=".55"/>
<path d="M236 372q-22-4-22-34 0-44 40-54l62-14 60-62q14-14 36-14h170q24 0 38 18l44 60 74 14q38 8 38 44v28q0 14-16 14z" fill="url(#body)"/>
<path d="M338 268l48-48q8-8 20-8h66v56zM488 212h92q14 0 22 12l32 44H488z" fill="url(#glass)"/>
<path d="M214 322h562v10H214z" fill="#a9bfdc"/><path d="M480 212v148" stroke="#a9bfdc" stroke-width="3"/><rect x="430" y="286" width="34" height="7" rx="3" fill="#8aa5c9"/><rect x="600" y="286" width="34" height="7" rx="3" fill="#8aa5c9"/>
<path d="M214 312q0-18 12-24l22-4v30z" fill="#E71E30"/><path d="M776 304l-40-12v22h40z" fill="#FFE28A"/>
<g><circle cx="330" cy="370" r="42" fill="#061B3D"/><circle cx="330" cy="370" r="22" fill="#C9DDFF"/><circle cx="330" cy="370" r="7" fill="#061B3D"/><circle cx="670" cy="370" r="42" fill="#061B3D"/><circle cx="670" cy="370" r="22" fill="#C9DDFF"/><circle cx="670" cy="370" r="7" fill="#061B3D"/></g>
<!-- barrier -->
<rect x="1080" y="236" width="34" height="136" rx="4" fill="#E71E30"/><rect x="1080" y="236" width="10" height="136" fill="#ff6a77"/>
<!-- plate, enlarged as the camera sees it -->
<g><path d="M760 344l66 24M760 352l66 90" stroke="#fff" stroke-width="3" fill="none"/><rect x="826" y="364" width="262" height="82" rx="10" fill="#fff" stroke="#061B3D" stroke-width="5"/><path d="M836 370h30v70h-30q-4 0-4-6v-58q0-6 4-6z" fill="#0A7A3B"/><text x="976" y="423" text-anchor="middle" class="pl">LEA-1856</text></g>
<g clip-path="url(#arm)" transform="rotate(72 1100 254)"><rect x="560" y="246" width="560" height="16" fill="#fff"/><g fill="#E71E30"><rect x="600" y="246" width="50" height="16"/><rect x="700" y="246" width="50" height="16"/><rect x="800" y="246" width="50" height="16"/><rect x="900" y="246" width="50" height="16"/><rect x="1000" y="246" width="50" height="16"/></g></g>
</svg>`;
};
