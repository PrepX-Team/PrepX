from decimal import Decimal
from .reporting import build_exam_report, export_csv, export_excel, report_charts
from results.services import (
    ExamStateError, finish_conducted_exam,
    get_conducted_exam_leaderboard,
    get_conducted_exam_summary,
)
import secrets
import os
from django.contrib import messages
from django.db import transaction
from django.db.models import Count, Q
from django.core.paginator import Paginator
from django.views.decorators.http import require_POST
from core.locking import exam_transaction
from django.shortcuts import get_object_or_404, redirect, render
import string
from xml.sax.saxutils import escape
from accounts.decorators import role_required
from notifications.services import exam_published
from questions.models import Question
from subjects.models import Subject, Topic
from .forms import ConductedExamForm, parse_selection
from core.validation import question_filters
from .locking import locked_exam
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponseBadRequest, HttpResponseForbidden
from django.http import JsonResponse
from django.utils import timezone
from datetime import timedelta
from .models import ConductedExam, ConductedExamQuestion
from django.conf import settings
from django.http import HttpResponse
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    Image,
    KeepTogether,
)

def _owned_exam_for_update(request, exam_id):
    try:
        return locked_exam(pk=exam_id, teacher=request.user)
    except ConductedExam.DoesNotExist as exc:
        raise Http404 from exc


@role_required('teacher')
def exam_list(request):
    status = request.GET.get('status', '')
    if status and status not in dict(ConductedExam.STATUS_CHOICES):
        return HttpResponseBadRequest('Unknown exam status.')
    exams = request.user.conducted_exams.all()
    counts = dict(exams.order_by().values_list('status').annotate(total=Count('pk')))
    if status:
        exams = exams.filter(status=status)
    exams = exams.annotate(question_count=Count('exam_questions')).order_by('-updated_at', '-pk')
    return render(request, 'teachers/exam_list.html', {
        'status': status,
        'tabs': [(key, label, counts.get(key, 0)) for key, label in ConductedExam.STATUS_CHOICES],
        'page_obj': Paginator(exams, 15).get_page(request.GET.get('page')),
    })


@role_required('teacher')
@exam_transaction
def create_exam(request, exam_id=None):
    exam = None
    if exam_id is not None:
        exam = (_owned_exam_for_update(request, exam_id) if request.method == 'POST'
                else get_object_or_404(ConductedExam, pk=exam_id, teacher=request.user))
        if exam.status != 'draft':
            return HttpResponseForbidden('Only draft exams can be edited.')

    form = ConductedExamForm(request.POST if request.method == 'POST' else None, instance=exam)
    if request.method == 'POST' and form.is_valid():
        exam = form.save(commit=False)
        exam.teacher = request.user
        exam.save()
        return redirect('teacher_select_exam_questions', exam_id=exam.pk)

    return render(request, 'teachers/create_exam.html', {'form': form, 'editing': exam is not None})


@role_required('teacher')
@require_POST
@exam_transaction
def delete_draft(request, exam_id):
    exam = _owned_exam_for_update(request, exam_id)
    if (exam.status != 'draft' or exam.exam_key or exam.started_at or exam.ends_at
            or exam.participants.exists() or exam.exam_questions.exclude(snapshot={}).exists()):
        return HttpResponseForbidden('Only unlaunched drafts can be deleted.')
    exam.delete()
    request.session.pop(f'prepx_exam_{exam_id}_selection_v2', None)
    messages.success(request, 'Draft deleted. Your question bank is unchanged.')
    return redirect('teacher_exam_list')


@role_required('teacher')
def select_exam_questions(request, exam_id):
    exam = get_object_or_404(ConductedExam, pk=exam_id, teacher=request.user)
    if exam.status != 'draft':
        return HttpResponseForbidden('Questions are locked after launch.')

    # Both buttons submit the entire selection, including off-screen questions.
    # An empty selection is meaningful and must never reload the saved paper.
    key = f'prepx_exam_{exam.pk}_selection_v2'
    filtering = request.method == 'POST' and request.POST.get('action') == 'filter'
    params = request.GET.copy()
    if request.method == 'POST':
        params.update(request.POST)
    source = params.get('source', 'all').strip()
    if source not in ('all', 'own', 'global'):
        return HttpResponseBadRequest('Invalid question source.')
    allowed = Question.available_to_teacher(request.user)
    try:
        filters = question_filters(params)
        if request.method == 'POST':
            selected = parse_selection(request.POST)
        elif 'selected_questions' in params or 'selection_complete' in params:
            # Accept bookmarks made with the previous filter form as a complete set.
            selected = parse_selection(params, carried=True)
        elif key in request.session:
            selected = request.session[key]
        else:
            selected = {str(item.question_id): str(item.marks) for item in exam.exam_questions.all()}
    except (ValueError, ValidationError):
        return HttpResponseBadRequest('Invalid question filter, ID or marks. Use 0.01 to 9999.99 marks.')

    if request.method == 'POST' and not filtering and selected:
        with transaction.atomic():
            locked = _owned_exam_for_update(request, exam_id)
            if locked.status != 'draft':
                return HttpResponseForbidden('Questions are locked after launch.')
            valid_ids = set(allowed.filter(pk__in=selected).values_list('pk', flat=True))
            if len(valid_ids) != len(selected):
                return HttpResponseBadRequest('One or more selected questions are unavailable.')
            locked.exam_questions.all().delete()
            ConductedExamQuestion.objects.bulk_create([
                ConductedExamQuestion(exam=locked, question_id=int(pk),
                                      marks=Decimal(marks), question_order=order)
                for order, (pk, marks) in enumerate(selected.items(), 1)
            ])
        request.session.pop(key, None)
        messages.success(request, 'Questions saved successfully.')
        return redirect('teacher_review_exam', exam_id=exam.pk)

    valid = {str(pk) for pk in allowed.filter(pk__in=selected).values_list('pk', flat=True)}
    if len(valid) != len(selected):
        if filtering:
            return HttpResponseBadRequest('One or more selected questions are unavailable.')
        selected = {pk: marks for pk, marks in selected.items() if pk in valid}
        messages.warning(request, 'Unavailable questions were removed from your selection.')
    if request.method == 'POST':
        request.session[key] = selected
        if not filtering:
            messages.error(request, 'Please select at least one question.')

    search = params.get('search', '').strip()
    questions = allowed.filter(**filters).select_related('subject', 'topic')
    if source == 'global':
        questions = questions.filter(is_global=True)
    elif source == 'own':
        questions = questions.filter(is_global=False)
    if search:
        questions = questions.filter(Q(question_text__icontains=search) | Q(explanation__icontains=search))
    questions = questions.order_by('subject__name', 'topic__name', 'id')
    hidden = selected.copy()
    for question in questions:
        pk = str(question.pk)
        question.is_selected = pk in selected
        question.selected_marks = hidden.pop(pk, '1')

    return render(request, 'teachers/select_exam_questions.html', {
        'exam': exam, 'questions': questions,
        'subjects': Subject.objects.filter(is_active=True),
        'topics': Topic.objects.filter(is_active=True, subject__is_active=True).select_related('subject'),
        'difficulty_levels': range(1, 11), 'source': source, 'search': search,
        'selected_subject': params.get('subject', ''),
        'selected_topic': params.get('topic', ''),
        'selected_difficulty': params.get('difficulty', ''),
        'hidden_questions': hidden, 'selected_questions': selected,
        'selected_question_count': len(selected),
    })


@role_required('teacher')
def review_exam(request, exam_id):

    exam = get_object_or_404(
        ConductedExam,
        pk=exam_id,
        teacher=request.user,
    )

    selected_questions = (
        ConductedExamQuestion.objects
        .filter(exam=exam)
        .select_related(
            'question',
            'question__subject',
            'question__topic',
        )
        .order_by('question_order')
    )

    total_questions = selected_questions.count()

    total_marks = sum(
        item.paper_marks
        for item in selected_questions
    )

    return render(
        request,
        'teachers/review_exam.html',
        {
            'exam': exam,
            'selected_questions': selected_questions,
            'total_questions': total_questions,
            'total_marks': total_marks,
        }
    )

@role_required('teacher')
@transaction.atomic
def launch_exam(request, exam_id):
    if request.method != 'POST':
        return redirect('teacher_review_exam', exam_id=exam_id)
    exam = _owned_exam_for_update(request, exam_id)
    if exam.status != 'draft':
        messages.error(request, 'This exam cannot be launched.')
        return redirect('teacher_review_exam', exam_id=exam_id)
    questions = list(exam.exam_questions.select_related('question'))
    if not questions:
        messages.error(request, 'You must select at least one question.')
        return redirect('teacher_review_exam', exam_id=exam_id)
    if Question.available_to_teacher(request.user).filter(
        pk__in=[item.question_id for item in questions],
    ).count() != len(questions):
        messages.error(request, 'Remove unavailable questions before launching.')
        return redirect('teacher_select_exam_questions', exam_id=exam_id)
    if any(item.question.correct_option not in ('A', 'B', 'C', 'D')
           or item.marks <= 0 for item in questions):
        messages.error(request, 'Check answer keys and marks before launching.')
        return redirect('teacher_review_exam', exam_id=exam_id)
    if max(sum(item.marks for item in questions), exam.negative_marks * len(questions)) >= 1000000:
        messages.error(request, 'The possible score exceeds the supported marks range.')
        return redirect('teacher_review_exam', exam_id=exam_id)
    for item in questions:
        item.freeze()
    ConductedExamQuestion.objects.bulk_update(questions, ['snapshot'])

    alphabet = string.ascii_uppercase + string.digits
    while True:
        exam.exam_key = ''.join(secrets.choice(alphabet) for _ in range(6))
        if not ConductedExam.objects.filter(exam_key=exam.exam_key).exists():
            break
    exam.status = 'waiting'
    exam.save(update_fields=['exam_key', 'status', 'updated_at'])
    exam_published(exam)
    messages.success(request, 'Exam launched successfully.')
    return redirect('teacher_exam_monitor', exam_id=exam.pk)


@role_required('teacher')
def exam_monitor(request, exam_id):

    exam = get_object_or_404(
        ConductedExam,
        pk=exam_id,
        teacher=request.user,
    )

    participants = exam.participants.select_related(
        'student'
    ).order_by('joined_at')

    return render(
        request,
        'teachers/exam_monitor.html',
        {
            'exam': exam,
            'participants': participants,
        }
    )


@role_required('teacher')
def exam_monitor_data(request, exam_id):

    exam = get_object_or_404(
        ConductedExam,
        pk=exam_id,
        teacher=request.user,
    )

    if (exam.status == 'ongoing' and exam.ends_at and timezone.now() >= exam.ends_at
            and exam.participants.filter(status='ongoing').exists()):
        finish_conducted_exam(exam.pk, request.user.pk, timeout_only=True)

    participants = (
        exam.participants
        .select_related('student')
        .order_by('joined_at')
    )

    return JsonResponse(
        {
            'exam_status': exam.status,

            'participants': [

                {
                    'id': participant.id,

                    'username': participant.student.username,

                    'full_name': participant.student.get_full_name(),

                    'joined_at': (
                        timezone.localtime(
                            participant.joined_at
                        ).strftime(
                            '%d %b %Y, %I:%M %p'
                        )
                    ),

                    'status': participant.status,

                    'score': participant.score,

                    'total_marks': participant.total_marks,

                    'violation_count': (
                        participant.violation_count
                    ),
                }

                for participant in participants
            ],
        }
    )

@role_required('teacher')
def previous_exam_monitor(request, exam_id):

    exam = get_object_or_404(
        ConductedExam,
        pk=exam_id,
        teacher=request.user,
        status='completed',
    )

    participants = exam.participants.select_related(
        'student'
    ).prefetch_related(
        'security_logs'
    ).order_by('joined_at')
    leaderboard = get_conducted_exam_leaderboard(exam)
    summary = get_conducted_exam_summary(leaderboard)

    return render(
        request,
        'teachers/previous_exam_monitor.html',
        {
            'charts': report_charts(exam, leaderboard),
            'possible_marks': sum(q.paper_marks for q in exam.exam_questions.all()),
            'exam': exam,
            'participants': participants,
            'leaderboard': leaderboard,
            'summary': summary,
        }
    )

@role_required('teacher')
@transaction.atomic
def start_exam(request, exam_id):
    if request.method != 'POST':
        return redirect('teacher_exam_monitor', exam_id=exam_id)
    exam = _owned_exam_for_update(request, exam_id)
    participants = exam.participants.filter(status='joined')
    if exam.status != 'waiting' or not 1 <= exam.duration_minutes <= 2**31 - 1:
        messages.error(request, 'This exam cannot be started.')
    elif not participants.exists():
        messages.error(request, 'At least one student must join before starting the exam.')
    else:
        exam.started_at = timezone.now()
        exam.ends_at = exam.started_at + timedelta(minutes=exam.duration_minutes)
        exam.status = 'ongoing'
        exam.save(update_fields=['status', 'started_at', 'ends_at', 'updated_at'])
        participants.update(status='ongoing', started_at=exam.started_at, updated_at=exam.started_at)
        messages.success(request, 'Exam has started successfully.')
    return redirect('teacher_exam_monitor', exam_id=exam_id)


@role_required('teacher')
def end_exam(request, exam_id):
    if request.method == 'POST':
        try:
            finish_conducted_exam(exam_id, request.user.pk)
        except ConductedExam.DoesNotExist as exc:
            raise Http404 from exc
        except ExamStateError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, 'Exam has been completed successfully.')
    return redirect('teacher_exam_monitor', exam_id=exam_id)


@role_required('teacher')
def previous_conducted_exams(request):

    exams = ConductedExam.objects.filter(
        teacher=request.user,
        status='completed',
    ).prefetch_related(
        'participants',
        'exam_questions',
    ).order_by('-updated_at')

    return render(
        request,
        'teachers/previous_conducted_exams.html',
        {
            'exams': exams,
        }
    )

@role_required('teacher')
def ongoing_exams(request):

    exams = ConductedExam.objects.filter(
        teacher=request.user,
        status='ongoing',
    ).order_by('-started_at')

    return render(
        request,
        'teachers/ongoing_exams.html',
        {
            'exams': exams,
        }
    )

@role_required('teacher')
def previous_exam_pdf(request, exam_id):
    """Download the owning teacher's completed examination report."""
    exam = get_object_or_404(
        ConductedExam,
        pk=exam_id,
        teacher=request.user,
        status='completed',
    )

    report = build_exam_report(exam)
    leaderboard = report['leaderboard']
    summary = report['summary']
    participants = report['participants']
    total_students = report['total_students']
    total_questions = report['total_questions']
    total_possible_marks = report['total_possible_marks']

    # =========================================================
    # BRAND COLORS / PDF RESPONSE
    # =========================================================
    BRAND_DARK = colors.HexColor('#3B2418')
    BRAND_GOLD = colors.HexColor('#F4B400')
    BRAND_LIGHT_GOLD = colors.HexColor('#FFF6D8')
    TEXT_DARK = colors.HexColor('#292524')
    TEXT_MUTED = colors.HexColor('#78716C')
    BORDER = colors.HexColor('#E7E5E4')
    LIGHT_BG = colors.HexColor('#FAFAF9')
    DANGER = colors.HexColor('#B91C1C')

    response = HttpResponse(content_type='application/pdf')
    response['Content-Disposition'] = (
        f'attachment; filename="PrepX_Exam_Report_{exam.id}.pdf"'
    )

    document = SimpleDocTemplate(
        response,
        pagesize=landscape(A4),
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
        title=f'PrepX - {exam.exam_name} Report',
        author='PrepX',
    )
    page_width, page_height = landscape(A4)
    content_width = page_width - 30 * mm

    # =========================================================
    # STYLES
    # =========================================================
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        'ReportTitle',
        parent=styles['Title'],
        fontName='Helvetica-Bold',
        fontSize=18,
        leading=22,
        textColor=colors.white,
        alignment=TA_LEFT,
        spaceAfter=2,
    )
    subtitle_style = ParagraphStyle(
        'ReportSubtitle',
        parent=styles['Normal'],
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor('#E7E5E4'),
    )
    section_style = ParagraphStyle(
        'Section',
        parent=styles['Heading2'],
        fontSize=12,
        leading=15,
        textColor=TEXT_DARK,
        spaceAfter=8,
    )
    normal_style = ParagraphStyle(
        'NormalCustom',
        parent=styles['Normal'],
        fontSize=8,
        leading=10,
        textColor=TEXT_DARK,
        wordWrap='CJK',
    )
    small_style = ParagraphStyle(
        'Small',
        parent=normal_style,
        fontSize=7,
        leading=9,
        textColor=TEXT_MUTED,
    )
    card_label_style = ParagraphStyle(
        'CardLabel',
        parent=styles['Normal'],
        fontSize=7,
        leading=9,
        textColor=TEXT_MUTED,
    )
    card_value_style = ParagraphStyle(
        'CardValue',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=16,
        leading=19,
        textColor=TEXT_DARK,
    )
    date_value_style = ParagraphStyle(
        'DateValue',
        parent=card_value_style,
        fontSize=11,
        leading=14,
    )
    table_header_style = ParagraphStyle(
        'TableHeader',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=7,
        leading=9,
        textColor=colors.white,
        alignment=TA_CENTER,
    )

    def paragraph(value, style=normal_style):
        return Paragraph(escape(str(value)), style)

    def card(label, value, value_style=card_value_style):
        return [
            paragraph(label, card_label_style),
            Spacer(1, 2),
            paragraph(value, value_style),
        ]

    def card_table(items, background, border, height):
        table = Table(
            [items],
            colWidths=[content_width / len(items)] * len(items),
            rowHeights=[height],
        )
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), background),
            ('BOX', (0, 0), (-1, -1), 0.6, border),
            ('INNERGRID', (0, 0), (-1, -1), 0.5, border),
            ('LEFTPADDING', (0, 0), (-1, -1), 5 * mm),
            ('RIGHTPADDING', (0, 0), (-1, -1), 5 * mm),
            ('TOPPADDING', (0, 0), (-1, -1), 3 * mm),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3 * mm),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ]))
        return table

    def display_date(value):
        if value is None:
            return '-'
        return timezone.localtime(value).strftime('%d %b %Y, %I:%M %p')

    # =========================================================
    # PAGE FOOTER
    # =========================================================
    def draw_footer(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(BORDER)
        canvas.setLineWidth(0.5)
        canvas.line(
            15 * mm, 10 * mm,
            page_width - 15 * mm, 10 * mm,
        )
        canvas.setFont('Helvetica', 7)
        canvas.setFillColor(TEXT_MUTED)
        canvas.drawString(
            15 * mm, 6 * mm,
            'PrepX - Conducted Examination Report',
        )
        canvas.drawRightString(
            page_width - 15 * mm, 6 * mm,
            f'Page {doc.page}',
        )
        canvas.restoreState()

    elements = []

    # =========================================================
    # HEADER
    # =========================================================
    logo_path = os.path.join(
        settings.BASE_DIR, 'static', 'images', 'prepx-logo.png',
    )
    header_content = []

    if os.path.exists(logo_path):
        header_content.extend([
            Image(
                logo_path,
                width=35 * mm,
                height=8 * mm,
                kind='proportional',
            ),
            Spacer(1, 1 * mm),
        ])

    header_content.extend([
        Paragraph('CONDUCTED EXAMINATION REPORT', title_style),
        paragraph(exam.exam_name, subtitle_style),
    ])

    header_table = Table(
        [[header_content]],
        colWidths=[content_width],
        # Let the header grow if the logo or exam title needs more space.
    )
    header_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), BRAND_DARK),
        ('LEFTPADDING', (0, 0), (-1, -1), 10 * mm),
        ('RIGHTPADDING', (0, 0), (-1, -1), 10 * mm),
        ('TOPPADDING', (0, 0), (-1, -1), 4 * mm),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4 * mm),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))
    elements.extend([header_table, Spacer(1, 6 * mm)])

    # =========================================================
    # EXAM INFORMATION
    # =========================================================
    completed_date = display_date(exam.ends_at)
    joined_students = exam.participants.count()

    info_cards = [
        card('EXAM DATE', completed_date, date_value_style),
        card('DURATION', f'{exam.duration_minutes} minutes'),
        card('QUESTIONS', total_questions),
        card('STUDENTS JOINED', joined_students),
    ]
    elements.extend([
        card_table(info_cards, LIGHT_BG, BORDER, 20 * mm),
        Spacer(1, 4 * mm),
        Paragraph('Performance Summary', section_style),
    ])

    # Summary uses evaluated students only, including negative scores.
    summary_cards = [
        card('EVALUATED STUDENTS', total_students),
        card('AVERAGE SCORE', f"{summary['average_score']:.2f}"),
        card('HIGHEST SCORE', f"{summary['highest_score']:.2f}"),
        card('TOTAL MARKS', f'{total_possible_marks:.2f}'),
    ]
    elements.extend([
        card_table(
            summary_cards, BRAND_LIGHT_GOLD, BRAND_GOLD, 20 * mm,
        ),
        Spacer(1, 5 * mm),
        Paragraph('Student Results', section_style),
    ])

    # =========================================================
    # STUDENT RESULTS TABLE
    # =========================================================
    headers = [
        'RANK', 'STUDENT', 'JOINED AT', 'SUBMITTED AT',
        'STATUS', 'SCORE', 'ACCURACY', 'TIME TAKEN', 'VIOLATIONS',
    ]
    table_data = [
        [paragraph(header, table_header_style) for header in headers]
    ]
    violation_rows = []

    for row_index, item in enumerate(leaderboard, start=1):
        participant = item['participant']
        student = participant.student
        student_name = student.get_full_name() or student.username

        accuracy = f"{item['accuracy']:.2f}%" if item['accuracy'] is not None else 'N/A'
        score_percentage = (f"{item['score_percentage']:.2f}%"
                            if item['score_percentage'] is not None else 'N/A')
        score = participant.score or Decimal('0')
        marks = participant.total_marks or Decimal('0')
        student_paragraph = Paragraph(
            f'<b>{escape(student_name)}</b><br/>'
            f'<font color="#78716C" size="7">'
            f'@{escape(student.username)}</font>',
            normal_style,
        )

        if participant.status == 'submitted':
            status_text = 'Submitted'
            status_color = '#15803D'
        else:
            status_text = 'Auto Submitted'
            status_color = '#B91C1C'

        status_paragraph = Paragraph(
            f'<font color="{status_color}">'
            f'<b>{status_text}</b></font>',
            normal_style,
        )
        score_paragraph = Paragraph(
            f'<b>{score:.2f}</b><br/>'
            f'<font color="#78716C">/ {marks:.2f}</font><br/>{score_percentage}',
            normal_style,
        )

        violation_count = participant.violation_count or 0
        violation_color = (
            '#B91C1C' if violation_count else '#15803D'
        )
        violation_paragraph = Paragraph(
            f'<font color="{violation_color}">'
            f'<b>{violation_count}</b></font>',
            normal_style,
        )
        if violation_count:
            violation_rows.append(row_index)

        table_data.append([
            paragraph(item['rank']),
            student_paragraph,
            paragraph(display_date(participant.joined_at), small_style),
            paragraph(display_date(participant.submitted_at), small_style),
            status_paragraph,
            score_paragraph,
            paragraph(accuracy),
            paragraph(item['time_taken'], small_style),
            violation_paragraph,
        ])

    if not leaderboard:
        table_data.append([
            paragraph('No finalized results are available.', small_style),
            '', '', '', '', '', '', '', '',
        ])

    # Landscape A4: 297 - 30 mm margins = 267 mm of available width.
    # All nine columns fit within that width.
    student_table = Table(
        table_data,
        repeatRows=1,
        colWidths=[
            12 * mm, 49 * mm, 34 * mm, 34 * mm, 31 * mm,
            28 * mm, 24 * mm, 34 * mm, 21 * mm,
        ],
        hAlign='LEFT',
    )
    student_table_style = [
        ('BACKGROUND', (0, 0), (-1, 0), BRAND_DARK),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
        ('BOX', (0, 0), (-1, -1), 0.7, BORDER),
        ('INNERGRID', (0, 0), (-1, -1), 0.4, BORDER),
        ('LEFTPADDING', (0, 0), (-1, -1), 2 * mm),
        ('RIGHTPADDING', (0, 0), (-1, -1), 2 * mm),
        ('TOPPADDING', (0, 0), (-1, -1), 3 * mm),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3 * mm),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (0, 0), (0, -1), 'CENTER'),
        ('ALIGN', (5, 1), (8, -1), 'CENTER'),
    ]
    if not leaderboard:
        student_table_style.append(('SPAN', (0, 1), (-1, 1)))

    for row_index in violation_rows:
        student_table_style.append(
            ('LINEBEFORE', (8, row_index), (8, row_index), 2, DANGER)
        )

    student_table.setStyle(TableStyle(student_table_style))
    elements.append(student_table)

    # =========================================================
    # REPORT NOTE
    # =========================================================
    elements.append(Spacer(1, 4 * mm))
    note = (
        'Ranks are ordered by higher score, then shorter exact '
        'completion time. Only finalized submissions with valid '
        'start and submission times are ranked. '
        'Accuracy is correct answers divided by total exam questions. '
        'Score percentages are marks earned / total marks, including penalties. '
        'Violation counts are based on recorded exam security events.'
    )
    report_note = Table(
        [[Paragraph(
            '<b>PrepX Security &amp; Evaluation</b><br/>'
            f'<font color="#78716C">{escape(note)}</font>',
            normal_style,
        )]],
        colWidths=[content_width],
    )
    report_note.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), LIGHT_BG),
        ('BOX', (0, 0), (-1, -1), 0.6, BORDER),
        ('LEFTPADDING', (0, 0), (-1, -1), 5 * mm),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5 * mm),
        ('TOPPADDING', (0, 0), (-1, -1), 4 * mm),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4 * mm),
    ]))
    elements.append(report_note)

    document.build(
        elements,
        onFirstPage=draw_footer,
        onLaterPages=draw_footer,
    )
    return response


def _download_exam_report(request, exam_id, file_format):
    exam = get_object_or_404(
        ConductedExam,
        pk=exam_id,
        teacher=request.user,
        status='completed',
    )
    report = build_exam_report(exam)

    if file_format == 'csv':
        content = export_csv(report)
        content_type = 'text/csv; charset=utf-8'
    elif file_format == 'xlsx':
        content = export_excel(report)
        content_type = (
            'application/vnd.openxmlformats-officedocument.'
            'spreadsheetml.sheet'
        )
    else:
        raise ValueError('Unsupported report format.')

    response = HttpResponse(content, content_type=content_type)
    response['Content-Disposition'] = (
        f'attachment; filename="PrepX_Exam_Report_{exam.id}.{file_format}"'
    )
    return response


@role_required('teacher')
def previous_exam_csv(request, exam_id):
    return _download_exam_report(request, exam_id, 'csv')


@role_required('teacher')
def previous_exam_excel(request, exam_id):
    return _download_exam_report(request, exam_id, 'xlsx')
