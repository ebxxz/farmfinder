-- Mini-Auszug im Format von forever-db (tools/slice.py)
ForeverDB = ForeverDB or {}
local D = ForeverDB
D.meta = {build="2026-11-30",counts={npc=6}}
D.npc = D.npc or {}
;(function() local t = D.npc
t[2580]={"Elder Mistvale Gorilla",nil,32,33,0}
t[2591]={"Syndicate Magus",nil,35,36,1}
t[639]={"Edwin VanCleef",nil,20,20,3}
t[99]={"Kobold",nil,5,6,0}
t[500]={"Arathi Guard",nil,30,31,0}
t[501]={"Lonely Ogre",nil,32,32,0}
t[600]={"Defias Pirate",nil,32,33,0}
end)()
D.obj = D.obj or {}
;(function() local t = D.obj
t[1624]={"Kingsblood"}
t[180582]={"Oily Blackmouth School"}
t[2846]={"Battered Chest"}
end)()
D.item = D.item or {}
;(function() local t = D.item
t[4306]={"Silk Cloth",1,0}
t[4338]={"Mageweave Cloth",1,0}
t[3356]={"Kingsblood",1,0,nil,7,9,0,134183}
t[4234]={"Heavy Leather",1,0,nil,7,6,0,134256}
t[6358]={"Oily Blackmouth",1,0,nil,7,11,0,134302}
end)()
D.drop = D.drop or {}
;(function() local t = D.drop
t[4306]={2580,4000,2591,3000,639,5000,99,1000,500,9000,501,9000,600,0}
t[4338]={2580,500}
end)()
D.odrop = D.odrop or {}
;(function() local t = D.odrop
t[3356]={1624,10000,2846,300}
t[6358]={180582,8500}
end)()
D.skin = D.skin or {}
;(function() local t = D.skin
t[4234]={2580,5000}
t[4306]={2580,10000}
end)()
D.gold = D.gold or {}
;(function() local t = D.gold
t[2580]={150,50,300,40}
end)()
D.nfac = D.nfac or {}
;(function() local t = D.nfac
t[500]="AH"
end)()
D.spw = D.spw or {}
;(function() local t = D.spw
t["c2580"]={{0,-1500,-2500,-1510,-2510,-1520,-2490,-1530,-2520}}
t["c2591"]={{0,-1400,-2400,-1410,-2410,-1420,-2420}}
t["c500"]={{0,-1450,-2450,-1460,-2460,-1470,-2470}}
t["c501"]={{0,-1450,-2450}}
t["c99"]={{0,-9000,0,-9010,10,-9020,20}}
t["c600"]={{36,-100,-700,-110,-710,-120,-720}}
t["o1624"]={{0,-1600,-2600}}
t["o180582"]={{0,-1700,-2700}}
end)()
D.spm = D.spm or {}
D.umap = D.umap or {}
;(function() local t = D.umap
t[1415]={"Eastern Kingdoms",947,2,0}
t[1417]={"Arathi Highlands",1415,3,2}
t[1429]={"Elwynn Forest",1415,3,2}
end)()
D.umaa = D.umaa or {}
;(function() local t = D.umaa
t[1]={1417,0,45,0,0,1,1,-2000,-3000,-1000000,-1000,-2000,1000000}
t[2]={1429,0,12,0,0,1,1,-10000,-1000,-1000000,-8000,1000,1000000}
end)()
D.zbord = D.zbord or {}
;(function() local t = D.zbord
t[45]={c=0,ui=1417,n=1,w={{-2000,-3000,-1000,-3000,-1000,-2000,-2000,-2000}}}
end)()
