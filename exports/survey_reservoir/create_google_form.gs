/**
 * Google Apps Script — Tạo tự động Google Form khảo sát người dùng
 * cho Luận văn Tốt nghiệp (Phase 2): Hệ thống Micro-Content Video tương tác.
 *
 * Chủ đề đối chứng (Controlled Ablation trên cùng 1 chủ đề Reservoir Sampling):
 *   - Phiên bản A: Video Slide tĩnh (Không Manim, Không Checkpoint)
 *   - Phiên bản B: Video Hoạt ảnh Manim (Không Checkpoint)
 *   - Phiên bản C: Video Hoạt ảnh Manim + Điểm dừng dự đoán Checkpoint
 *
 * Hướng dẫn chạy (5 giây):
 *   1. Mở https://script.google.com và bấm "New project" (Dự án mới).
 *   2. Xóa code mẫu trong Code.gs, dán toàn bộ file này vào và bấm Ctrl+S.
 *   3. Chọn hàm `createMicroContentSurveyForm` ở thanh công cụ rồi bấm "Run".
 *   4. Cấp quyền (Authorize) khi được hỏi, sau đó xem Execution Log để lấy:
 *      - Link chỉnh sửa Form (dùng để gắn video YouTube Unlisted hoặc link web).
 *      - Link gửi người khảo sát.
 */

function addLikertScale_(form, title, helpText) {
  var item = form.addScaleItem();
  item.setTitle(title);
  if (helpText) {
    item.setHelpText(helpText);
  }
  item.setBounds(1, 5);
  item.setLabels('1 - Rất kém / Hoàn toàn không đồng ý', '5 - Rất tốt / Hoàn toàn đồng ý');
  item.setRequired(true);
  return item;
}

function createMicroContentSurveyForm() {
  var form = FormApp.create('Khảo sát Đánh giá Hệ thống Micro-Content Video Tương tác (Reservoir Sampling)');
  form.setDescription(
    'Xin chào bạn! Đây là khảo sát phục vụ Luận văn Tốt nghiệp về hệ thống tạo video bài giảng ngắn ' +
    'tích hợp hoạt ảnh thuật toán Manim và điểm dừng dự đoán (In-Video Checkpoint).\n\n' +
    'Bạn sẽ lần lượt xem 3 phiên bản video ngắn (khoảng 45–75 giây/video) cùng giải thích thuật toán ' +
    'Reservoir Sampling (Lấy mẫu hồ chứa trong Big Data), sau đó đánh giá cảm nhận ở mỗi phiên bản.\n' +
    'Thời gian hoàn thành dự kiến: 5–7 phút. Xin chân thành cảm ơn sự đóng góp của bạn!'
  );
  form.setProgressBar(true);
  form.setCollectEmail(false);
  form.setConfirmationMessage(
    'Cảm ơn bạn đã hoàn thành khảo sát! Phản hồi của bạn là dữ liệu thực nghiệm quý giá cho luận văn.'
  );

  // =========================================================================
  // PHẦN 1: THÔNG TIN NGƯỜI THAM GIA
  // =========================================================================
  form.addPageBreakItem().setTitle('Phần 1: Thông tin người tham gia');

  var roleItem = form.addMultipleChoiceItem();
  roleItem.setTitle('1. Vai trò / Trình độ hiện tại của bạn')
    .setChoiceValues([
      'Sinh viên năm 1–2 ngành CNTT / Khoa học Máy tính',
      'Sinh viên năm 3–4 ngành CNTT / Khoa học Máy tính',
      'Sinh viên ngành kỹ thuật khác / Đã đi làm',
      'Giảng viên / Trợ giảng'
    ])
    .setRequired(true);

  addLikertScale_(
    form,
    '2. Trước khảo sát này, bạn đã quen thuộc với thuật toán Reservoir Sampling ở mức độ nào?',
    '1 = Chưa từng nghe qua; 5 = Hiểu rất rõ bản chất toán học và cài đặt.'
  );

  // =========================================================================
  // PHẦN 2: PHIÊN BẢN A — SLIDE TĨNH (KHÔNG MANIM, KHÔNG CHECKPOINT)
  // =========================================================================
  var secA = form.addPageBreakItem();
  secA.setTitle('Phần 2: Phiên bản A — Video Slide tĩnh (Không Manim, Không Checkpoint)');
  secA.setHelpText(
    'Hãy mở link bên dưới để xem Video A trực tiếp trên trình duyệt trước khi trả lời 4 câu hỏi:\n' +
    'https://plans-pose-loop-reservations.trycloudflare.com/learn/micro-content/61fc253a-3db6-49fe-8f73-816a483a54cd?sid=survey-learner'
  );

  // Ghi chú: Sau khi tạo Form, bạn có thể bấm nút "Add video" trên Google Forms tại Phần 2 để nhúng Video A.
  addLikertScale_(form, '[Video A] 1. Mức độ dễ hiểu cơ chế hoạt động của thuật toán');
  addLikertScale_(form, '[Video A] 2. Độ trực quan và khả năng thu hút của hình ảnh minh họa');
  addLikertScale_(form, '[Video A] 3. Nhịp độ giảng bài và sự đồng bộ giữa giọng đọc với hình ảnh');
  addLikertScale_(form, '[Video A] 4. Mức độ hứng thú khi theo dõi hết video');

  // =========================================================================
  // PHẦN 3: PHIÊN BẢN B — HOẠT ẢNH MANIM (KHÔNG CHECKPOINT)
  // =========================================================================
  var secB = form.addPageBreakItem();
  secB.setTitle('Phần 3: Phiên bản B — Video Hoạt ảnh Manim (Không Checkpoint)');
  secB.setHelpText(
    'Hãy mở link bên dưới để xem Video B (có hoạt ảnh chuyển động thuật toán Manim và giọng đọc đồng bộ) trước khi trả lời:\n' +
    'https://plans-pose-loop-reservations.trycloudflare.com/learn/micro-content/814c490f-80f1-4130-a894-027ae5b48430?sid=survey-learner'
  );

  addLikertScale_(form, '[Video B] 1. Mức độ dễ hiểu cơ chế hoạt động của thuật toán');
  addLikertScale_(form, '[Video B] 2. Độ trực quan và khả năng thu hút của hình ảnh minh họa');
  addLikertScale_(form, '[Video B] 3. Nhịp độ giảng bài và sự đồng bộ giữa giọng đọc với hình ảnh');
  addLikertScale_(form, '[Video B] 4. Mức độ hứng thú khi theo dõi hết video');

  // =========================================================================
  // PHẦN 4: PHIÊN BẢN C — HOẠT ẢNH MANIM + ĐIỂM DỪNG CHECKPOINT
  // =========================================================================
  var secC = form.addPageBreakItem();
  secC.setTitle('Phần 4: Phiên bản C — Video Hoạt ảnh Manim + Điểm dừng dự đoán (Checkpoint)');
  secC.setHelpText(
    'Hãy mở link bên dưới để trải nghiệm Video C trên trình phát web (video sẽ tự động dừng ở mốc 37.6 giây để bạn trả lời câu hỏi dự đoán trước khi xem tiếp phần giải thích):\n' +
    'https://plans-pose-loop-reservations.trycloudflare.com/learn/micro-content/f2170818-3049-4316-8984-0c64df163163?sid=survey-learner'
  );

  var cpItem = form.addMultipleChoiceItem();
  cpItem.setTitle(
    '[Trải nghiệm Checkpoint tại Video C] Tweet thứ 6 đi tới hộp mẫu kích thước 5 ô. ' +
    'Theo bạn nên giữ nó với xác suất bao nhiêu để cả 6 tweet có cơ hội như nhau?'
  );
  cpItem.setHelpText(
    'Đây chính là câu hỏi dừng giữa video (In-Video Prediction Checkpoint). ' +
    'Gợi ý kiểm tra lại sau khi xem phần giải thích: Đáp án đúng là 5/6 (= s/n); ' +
    'nếu được giữ, nó thay thế ngẫu nhiên 1 trong 5 tweet cũ đang nằm trong hộp.'
  );
  cpItem.setChoiceValues(['1/6', '1/2', '5/6', '1/5']);
  cpItem.setRequired(true);

  addLikertScale_(form, '[Video C] 1. Mức độ dễ hiểu cơ chế hoạt động của thuật toán');
  addLikertScale_(form, '[Video C] 2. Độ trực quan và khả năng thu hút của hình ảnh minh họa');
  addLikertScale_(form, '[Video C] 3. Nhịp độ giảng bài và sự đồng bộ giữa giọng đọc với hình ảnh');
  addLikertScale_(form, '[Video C] 4. Mức độ hứng thú khi theo dõi hết video');
  addLikertScale_(
    form,
    '[Video C] 5. Điểm dừng dự đoán (Checkpoint) giúp tôi chủ động suy nghĩ và nhớ bản chất thuật toán lâu hơn'
  );

  // =========================================================================
  // PHẦN 5: ĐÁNH GIÁ TỔNG THỂ & GÓP Ý
  // =========================================================================
  form.addPageBreakItem().setTitle('Phần 5: Đánh giá tổng thể & Góp ý');

  var prefItem = form.addMultipleChoiceItem();
  prefItem.setTitle('1. Nếu được chọn để tự học một thuật toán mới, bạn thích học theo phiên bản nào nhất?')
    .setChoiceValues([
      'Phiên bản A — Slide tĩnh (Không Manim, Không Checkpoint)',
      'Phiên bản B — Hoạt ảnh Manim (Không Checkpoint)',
      'Phiên bản C — Hoạt ảnh Manim + Điểm dừng dự đoán (Checkpoint)'
    ])
    .setRequired(true);

  addLikertScale_(
    form,
    '2. Mức độ sẵn sàng sử dụng hệ thống Micro-Content này để ôn tập / tự học các môn lập trình & thuật toán'
  );

  form.addParagraphTextItem()
    .setTitle('3. Điểm bạn ấn tượng nhất ở video Manim và tính năng Checkpoint là gì?')
    .setRequired(false);

  form.addParagraphTextItem()
    .setTitle('4. Theo bạn hệ thống cần cải thiện điểm nào (tốc độ đọc, kích thước chữ, nội dung, giao diện)?')
    .setRequired(false);

  Logger.log('=== TẠO GOOGLE FORM THÀNH CÔNG ===');
  Logger.log('Link chỉnh sửa (Edit URL): ' + form.getEditUrl());
  Logger.log('Link gửi khảo sát (Published URL): ' + form.getPublishedUrl());
}
