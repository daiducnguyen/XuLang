grammar XuLang;

// =====================================================================
//  XuLang v0.3 - a language for recording and managing expenses in Xu
//  One statement per line. There are 8 kinds of statement:
//    1. Record expenses  hôm nay: cơm tấm 40k, cf 29k
//    2. Declare a group  nhóm cafe = cf, trà sữa, highlands
//    3. Set a budget     ngân sách cafe 500k / tháng
//    4. Query            xem tổng cafe tháng này
//    5. Alert rule       khi chi(cafe, tuần) > 0.8 * ngân sách(cafe) thì báo "..."
//    6. Declare income   thu nhập lương 8tr / tháng
//    7. Savings goal     tiết kiệm 2tr / tháng
//    8. Delete expense   xoá hôm nay: cf 29k
//  Keywords are Vietnamese on purpose: they are the syntax of the language.
// =====================================================================

// ===== Parser rules =====
program     : NEWLINE* statement (NEWLINE+ statement)* NEWLINE* EOF ;

statement   : spend
            | groupDecl
            | budget
            | query
            | alertRule
            | income
            | savingGoal
            | deleteSpend
            ;

// ---- 1. Record expenses ----
spend       : (date COLON)? item (COMMA item)* ;        // hôm nay: cơm tấm 40k, cf 29k
item        : name MONEY ;                               // cơm tấm 40k
date        : HOM_NAY | HOM_QUA | DATE ;                 // today | yesterday | 20/11

// ---- 2. Declare a group ----
groupDecl   : NHOM name EQ name (COMMA name)* ;          // nhóm cafe = cf, trà sữa

// ---- 3. Set a budget ----
budget      : NGAN_SACH name MONEY SLASH period ;        // ngân sách cafe 500k / tháng

// ---- 4. Query ----
// Each alternative has a label (#...), so the visitor gets one method per kind of query
query       : XEM TONG name timeRange                    # totalQuery     // xem tổng cafe tháng này
            | XEM CHI_TIET name timeRange                # detailQuery    // xem chi tiết ăn uống tuần này
            | XEM TOP NUMBER NHOM timeRange              # topQuery       // xem top 3 nhóm tháng này
            | SO_SANH name timeRange VOI timeRange       # compareQuery   // so sánh cafe tháng này với tháng trước
            | XEM TRUNG_BINH name timeRange              # averageQuery   // xem trung bình ăn uống tháng này
            | XEM HAN_MUC                                # allowanceQuery // xem hạn mức
            ;
// Note: the rule must not be called "range" (it clashes with Python's built-in range)
timeRange   : period (NAY | TRUOC)                       // this/last: tháng này, tuần trước
            | HOM_NAY
            | HOM_QUA
            ;
period      : NGAY | TUAN | THANG | NAM ;                // day | week | month | year

// ---- 5. Alert rule ----
alertRule   : KHI cond THI BAO STRING ;                  // when <condition> then notify "<message>"

// Conditions: 3 precedence levels (or < and < not)
cond        : cond HOAC andCond                          // lowest level: "hoặc" (or)
            | andCond
            ;
andCond     : andCond VA notCond                         // "và" (and)
            | notCond
            ;
notCond     : KHONG notCond                              // highest level: "không" (not)
            | comparison
            | LPAREN cond RPAREN
            ;
comparison  : expr compOp expr ;
compOp      : GT | LT | GE | LE | EQ | NEQ ;

// Arithmetic: + - bind looser than * /
expr        : expr (PLUS | MINUS) term
            | term
            ;
term        : term (MUL | SLASH) factor
            | factor
            ;
factor      : MONEY
            | NUMBER
            | call
            | HAN_MUC                                    // daily allowance (Money): hạn mức
            | LPAREN expr RPAREN
            ;
call        : CHI LPAREN name COMMA period RPAREN        # spentCall      // amount spent: chi(cafe, tuần)
            | NGAN_SACH LPAREN name RPAREN               # budgetCall     // budget:       ngân sách(cafe)
            ;

// ---- 6. Declare income ----
income      : THU_NHAP name MONEY SLASH period ;         // thu nhập lương 8tr / tháng

// ---- 7. Savings goal ----
savingGoal  : TIET_KIEM MONEY SLASH period ;             // tiết kiệm 2tr / tháng

// ---- 8. Delete an expense that was entered by mistake ----
deleteSpend : XOA spend ;                                // xoá hôm nay: cf 29k

// ---- Names (items, groups) ----
// A name is one or more words. Soft keywords may still be used inside names,
// so "chi phí sửa xe", "xem phim" and "tiền nhà tháng 11" are all valid names.
name        : word+ ;
word        : WORD | NUMBER | softKeyword ;
softKeyword : NHOM | XEM | TONG | TOP | CHI | BAO | VA | KHONG | VOI
            | NGAY | TUAN | THANG | NAM | NAY | TRUOC
            ;

// ===== Lexer rules =====
// Multi-word keywords are a single token and allow several spaces in between.
// Thanks to longest match, "ngân sách" beats WORD "ngân", while "ngân hàng" stays two WORDs.
NGAN_SACH  : 'ngân' [ \t]+ 'sách' ;        // budget
HOM_NAY    : 'hôm' [ \t]+ 'nay' ;          // today
HOM_QUA    : 'hôm' [ \t]+ 'qua' ;          // yesterday
CHI_TIET   : 'chi' [ \t]+ 'tiết' ;         // details
SO_SANH    : 'so' [ \t]+ 'sánh' ;          // compare
THU_NHAP   : 'thu' [ \t]+ 'nhập' ;         // income
TIET_KIEM  : 'tiết' [ \t]+ 'kiệm' ;        // savings goal
HAN_MUC    : 'hạn' [ \t]+ 'mức' ;          // daily allowance
TRUNG_BINH : 'trung' [ \t]+ 'bình' ;       // average

// Single-word keywords (declared BEFORE WORD so they win when the lengths are equal)
KHI    : 'khi' ;        // when
THI    : 'thì' ;        // then
HOAC   : 'hoặc' ;       // or
NHOM   : 'nhóm' ;       // group
XEM    : 'xem' ;        // show
TONG   : 'tổng' ;       // total
TOP    : 'top' ;
CHI    : 'chi' ;        // spend
BAO    : 'báo' ;        // notify
VA     : 'và' ;         // and
KHONG  : 'không' ;      // not
VOI    : 'với' ;        // with
NGAY   : 'ngày' ;       // day
TUAN   : 'tuần' ;       // week
THANG  : 'tháng' ;      // month
NAM    : 'năm' ;        // year
NAY    : 'này' ;        // this
TRUOC  : 'trước' ;      // last
XOA    : 'xoá' | 'xóa' ; // delete (both spellings are common)

// Values
MONEY  : DIGIT+ ('.' DIGIT+)? ('k' | 'tr')               // 40k, 2.5tr
       | DIGIT+ 'tr' DIGIT+                               // 3tr5 = 3,500,000
       | DIGIT+ 'đ'                                       // 40000đ
       ;
DATE   : DIGIT DIGIT? '/' DIGIT DIGIT? ('/' DIGIT DIGIT DIGIT DIGIT)? ;   // 20/11, 20/11/2026
NUMBER : DIGIT+ ('.' DIGIT+)? ;                          // 3, 0.8
STRING : '"' ~["\r\n]* '"' ;                             // "Sắp vượt ngân sách!"

// Symbols
COLON  : ':' ;
COMMA  : ',' ;
LPAREN : '(' ;
RPAREN : ')' ;
PLUS   : '+' ;
MINUS  : '-' ;
MUL    : '*' ;
SLASH  : '/' ;                                           // both division and "per" (500k / tháng)
GE     : '>=' ;
LE     : '<=' ;
NEQ    : '!=' ;
GT     : '>' ;
LT     : '<' ;
EQ     : '=' ;

// Ordinary words: Latin letters plus Vietnamese letters with diacritics
WORD   : LETTER (LETTER | DIGIT | '-')* ;

NEWLINE : '\r'? '\n' ;                                   // ends a statement
COMMENT : '#' ~[\r\n]* -> skip ;                         // # comment
WS      : [ \t]+ -> skip ;

fragment DIGIT  : [0-9] ;
// Letter ranges: À-Ö, Ø-ö, ø-ɏ (ă đ ĩ ũ ơ ư ...), Ḁ-ỿ (ạ ả ấ ầ ... ỹ); × and ÷ are skipped
fragment LETTER : [a-zA-Z\u00C0-\u00D6\u00D8-\u00F6\u00F8-\u024F\u1E00-\u1EFF] ;
